# INVOKE 2 — C24 a C33: la pantalla del encuestador, la descarga del CDR y la documentación del asignador

Dec 9, 2026 · @Equipos

Defecto de la estación hallado probando el piloto. Es chico y de pantalla — no toca la base ni los datos — pero deja al encuestador frente a un error crudo del navegador. Va aparte de C21 a C23, que ya están implementados, porque se puede desplegar solo. C25, agregado después, es un pedido de funcionalidad sobre la misma pantalla: que en preview la llamada salga sola.

## El defecto

### Qué ve el encuestador

Clasifica un intento — en la prueba, teléfono 4 y rechazo — y el cuestionario del caso que acaba de cerrar **sigue dibujado en pantalla**, con sus preguntas y sus botones. Alrededor, todo lo demás ya se vació: la cabecera dice «SIN LLAMADA», el cronómetro está en `00:00`, la ficha del contacto dice «Sin caso en pantalla» y el historial muestra un guión.

Si aprieta **Siguiente**, aparece el error del navegador tal cual:

> Cannot read properties of null (reading 'id')

Queda trabado: ningún botón de ese panel funciona, y nada le dice qué hacer. La única salida es recargar la página.

### Cómo se reproduce

1. Un estudio en modo **preview** con un solo caso disponible (o con el pool ya agotado).
2. Entrar al puesto, pedir el caso, llamar y abrir el cuestionario.
3. Clasificar el intento con cualquier disposición que cierre o libere el caso.
4. El cuestionario queda en pantalla. Apretar **Siguiente**.

No pasa en power ni en predictivo: esos modos sí repintan. Tampoco pasa cuando quedan casos en el pool, porque el caso siguiente sobrescribe la pantalla.

### La causa

Está en `web/js/estacion.js`, en el camino que sigue a clasificar. `siguienteOEsperar` limpia el estado y después se bifurca:

```js
S.caso = null; S.llamada = null; S.conectada = false; S.respuestas = {}; ...
pintarFicha();
pintarLlamada();
contarAgendas();
if (S.estado === 'disponible' && S.modo === 'preview') return pedirCaso().catch(() => pintarEspera());
pintarEspera();   // ← en preview nunca se llega acá
```

En preview sale por el `return`, así que `pintarEspera()` solo corre **dentro del `catch`**: nada más cuando el pedido al servidor **falla**. Y el pedido no falla:

```js
async function pedirCaso() {
  const r = await api('POST', '/api/estacion/siguiente');
  if (r.sesion_cerrada) { await sesionCerrada(r.sesion_cerrada); return; }
  if (!r.caso) { toast('No hay casos disponibles en este momento.', ''); return; }   // ← acá
  await mostrarCaso(r.caso);
}
```

El servidor responde correctamente que no hay caso, se muestra el aviso y la función **devuelve sin repintar nada**. El `div` del cuestionario sigue con el HTML del caso anterior y sus manejadores vivos, pero `S.caso` ya vale `null`.

Al apretar Siguiente, `avanzar` arma la URL con `S.caso.id` y ahí revienta. Lo mismo haría **Terminar y clasificar**, y cualquier otro botón del panel: hay trece lugares en el archivo que leen `S.caso.algo` sin preguntar antes si hay caso.

Dos cosas que lo explican del todo:

- `pintarEspera()` empieza con `if (S.caso) return;`, o sea que estaba pensada para correr justo en esta situación. Simplemente no se la llama.
- En power y predictivo el `return` de la línea anterior no se toma, así que se ejecuta `pintarEspera()` y la pantalla queda bien. Por eso el defecto solo se ve en preview.

## Qué hay que arreglar

El arreglo de fondo es una línea. Los otros requisitos existen porque un solo repintado olvidado no debería poder dejar al encuestador frente a un `TypeError`: la pantalla tiene que ser incapaz de quedar así, no solo «no quedar así esta vez».

### Objetivo

Que después de clasificar, el encuestador vea siempre un panel que le diga qué está pasando y qué puede hacer, aunque no haya casos para darle.

### No-objetivos

- **Reescribir el manejo de estado de la estación.** Es un archivo sin paso de build (regla 10) y el defecto es puntual: se arregla donde está, no se refactoriza de paso.
- **Pedir casos automáticamente hasta que aparezca uno.** Si el pool está vacío, la pantalla lo dice y el encuestador decide; no se agrega un ciclo de reintentos.

### Requisitos

**P0**

**R24.1 — Repintar cuando no hay caso.** `pedirCaso` llama a `pintarEspera()` en la rama de «no hay casos», no solo en el `catch`. El aviso que ya se muestra se mantiene.

- [ ] Dado un estudio en preview con el pool agotado, cuando el encuestador clasifica el último caso, la pantalla pasa a «Listo para el próximo caso» con el botón **Pedir caso**, y el cuestionario anterior desaparece.
- [ ] El aviso «No hay casos disponibles en este momento» sigue apareciendo.
- [ ] Apretar **Pedir caso** con el pool todavía vacío repite el aviso y deja la misma pantalla, sin acumular nada.
- [ ] En power y predictivo el comportamiento no cambia.

**R24.2 — Ningún botón del cuestionario toca un caso que no está.** Los manejadores del panel de entrevista — **Siguiente**, **Atrás**, **Terminar y clasificar** — y los del panel de llamada cortan temprano si `S.caso` es `null`: muestran «Ese caso ya se cerró» y repintan la espera, en lugar de armar una URL con `S.caso.id`.

- [ ] Ningún error sin atrapar llega a la consola del navegador en ese escenario.
- [ ] El mensaje está en el idioma y el tono del resto de la estación, no es el texto del navegador.

**R24.3 — Una sola puerta de salida.** El retorno temprano de `siguienteOEsperar` en preview es el origen del problema: dos caminos que tenían que repintar y solo uno lo hacía. Reordenar esa función para que **todos** los caminos pasen por el repintado antes de pedir el próximo caso.

- [ ] Después del cambio no queda ningún `return` en esa función que se saltee `pintarEspera()`.
- [ ] El caso nuevo, cuando lo hay, sigue sobrescribiendo la pantalla sin parpadeo visible.

**P1**

**R24.4 — Un error sin atrapar no deja la pantalla muda.** Un manejador global de errores en la estación que, ante cualquier excepción no prevista, muestre un aviso con sentido y ofrezca recargar. Hoy el encuestador ve el texto crudo del navegador y no sabe que recargar lo arregla.

**R24.5 — Prueba de regresión.** Un test que cubra la secuencia: clasificar con el pool vacío y comprobar que el panel de entrevista ya no tiene los botones del cuestionario. Es el tipo de defecto que vuelve en cuanto alguien agrega otro modo de discado.

**P2**

- Revisar los otros trece lugares que leen `S.caso` sin guarda, por si alguno es alcanzable por otro camino.

## Alcance, daño y despliegue

### Qué toca

|  |  |
| --- | --- |
| **Hosting** | `web/js/estacion.js`: `pedirCaso`, `siguienteOEsperar` y los manejadores del panel de entrevista |
| **Base** | Nada. Ninguna migración |
| **Functions** | Nada. El endpoint `/api/estacion/siguiente` responde bien: devolver «sin caso» es la respuesta correcta |
| **Cloud Run** | Nada |

### Daño

**Ninguno en los datos.** El intento se clasificó, el caso se cerró o se liberó y los eventos quedaron bien: el error ocurre después, y solo en el navegador. No hay nada que reparar ni que contar en la base.

El daño es de operación y todavía no se produjo, porque los encuestadores no están usando el sistema. Cuando lo usen, el escenario es frecuente al final de un operativo: la muestra se agota y los últimos encuestadores en clasificar se quedan con la pantalla trabada. Sin saber que hay que recargar, lo más probable es que llamen a coordinación o que se queden parados.

Costo de infraestructura: **cero**.

### Despliegue

Solo Hosting, con `scripts/desplegar_web.sh hosting`. **No corta llamadas** ni toca la telefonía: el encuestador que esté en medio de una entrevista la termina con la versión vieja y toma la nueva al recargar. Se puede desplegar en horario de sala.

Va con su guía `docs/DESPLIEGUE - C24 el cuestionario queda en pantalla.md` (regla 14), que va a ser corta: el despliegue, la comprobación de abajo y el «volver atrás», que es redesplegar el commit anterior.

### Cómo verificarlo

En el entorno desplegado, con un estudio de prueba en preview:

1. Dejar un solo caso disponible en el estudio.
2. Entrar al puesto, pedirlo, llamar y abrir el cuestionario.
3. Clasificar el intento con teléfono **4** y una disposición de encuesta que cierre el caso.
4. **Comprobá:** el panel pasa a «Listo para el próximo caso» con el botón **Pedir caso**; el cuestionario ya no está; aparece el aviso de que no hay casos; la consola del navegador no muestra ningún error.
5. Apretar **Pedir caso**: vuelve el aviso y la pantalla queda igual.

Si en el paso 4 el cuestionario sigue ahí, el arreglo no llegó: hay que revisar que el despliegue de Hosting haya tomado el archivo (el navegador puede estar sirviendo la versión vieja desde su caché; recargar forzando).

## C25 — Disparo automático en preview

### De qué se trata

Hoy, en preview, al encuestador le llega el caso con la ficha y un botón **Llamar** que aprieta cuando quiere. Entre que el caso aparece y la llamada sale hay un hueco que no produce nada: mirar, decidir, hacer clic. Multiplicado por cientos de casos por turno, es tiempo de sala que se paga y no disca.

El pedido es que ese comportamiento sea una opción del estudio. Si está apagada, la llamada sale sola en cuanto el caso se le asigna.

**El motivo es productividad, no control.** Que el encuestador pueda elegir a quién llama mirando la ficha es otro problema, y se resuelve con el botón «Devolver a la cola», que es un pedido aparte. Conviene no mezclarlos: el disparo automático no impide el descarte, solo lo deja ocurrir con la llamada ya saliendo.

### La escalera de modos

Un coordinador que ve «preview», «power» y además una casilla suelta de disparo automático tiene que entender tres cosas en vez de dos. El requisito es que la pantalla de administración presente **una sola escalera**, de menos a más agresiva:

|  | Modo | Qué hace |
| --- | --- | --- |
| 1 | **Manual** | El encuestador marca los números con el teclado |
| 2 | **Preview** | Le llega el caso y él decide cuándo llamar |
| 3 | **Preview con disparo automático** | Le llega el caso y la llamada sale sola. Una por encuestador, sin abandono posible |
| 4 | **Power** | El sistema mantiene `n` llamadas por encuestador disponible y le pasa la que atiendan |
| 5 | **Predictivo** | Lo mismo, con el lazo que ajusta `n` contra el abandono real |

Los escalones 4 y 5 no cambian en nada con este pedido.

### Decisiones tomadas

- **Disca al instante**, sin retardo configurable. Los encuestadores tienen el speech aprendido, y lo que cambia de caso a caso — el nombre, la ciudad — alcanza a leerse durante el tono, que son cinco a diez segundos con la ficha ya en pantalla.
- **Aplica a todo lo que le llega**: casos del pool, agendas, reservas y asignaciones del supervisor. Sin excepciones.
- **El teléfono lo elige el sistema**, salvo en modo manual, donde el encuestador marca.
- **No toca power ni predictivo.** El disparo no es un `n` y no compite con el pacer.

### Requisitos

**P0**

**R25.1 — El parámetro, sin romper `modo_discado`.** Un campo nuevo en `invoke.estudio`, booleano, que solo puede estar encendido cuando `modo_discado = 'preview'` (la base lo hace cumplir con un CHECK). **No** se agrega un quinto valor a `modo_discado`: ese campo se compara por igualdad en el asignador, en el pacer, en la estación y en los eventos ya escritos, y un valor nuevo rompe cada una de esas comparaciones en silencio.

- [ ] Encender el disparo en un estudio que no es preview se rechaza, en la base y en la pantalla.
- [ ] Cambiar el modo a power o manual apaga el disparo en la misma operación.
- [ ] Los estudios que ya existen quedan con el disparo apagado: el comportamiento de hoy no cambia solo.

**R25.2 — La escalera en administración.** Los cinco escalones como una sola lista de opciones excluyentes, en el orden de la tabla, cada uno con su línea de explicación. Los escalones 2 y 3 guardan el mismo `modo_discado` y difieren solo en el campo nuevo; el coordinador no ve esa distinción.

- [ ] Elegir el escalón 3 y guardar deja el estudio en `preview` con el disparo encendido.
- [ ] Los parámetros del pacer (`n_inicial`, `n_maximo`, `ajuste_automatico`) siguen apareciendo solo en los escalones 4 y 5.

**R25.3 — El disparo.** Con el escalón 3, en cuanto el caso queda asignado al encuestador el sistema origina la llamada, sin clic. Usa `invoke.telefono_a_discar`, que ya elige el menos llamado y a igualdad el orden de carga.

- [ ] Vale para los cinco caminos por los que un caso puede llegar: pool, reserva propia, reserva del supervisor, agenda general y agenda vencida.
- [ ] El evento `llamada_originada` es el mismo que el de una llamada a mano, con un dato que distingue que salió sola. Los reportes y la ficha técnica no cambian.
- [ ] El botón **Llamar** desaparece de la pantalla: no queda un botón que no hace nada.

**R25.4 — Cuando no se puede discar, no se disca.** El disparo respeta los mismos frenos que el botón:

| Situación | Qué pasa |
| --- | --- |
| El audio del puesto no está conectado | No sale la llamada; la pantalla lo dice y ofrece reintentar |
| El caso no tiene ningún teléfono discable | No sale; queda el camino de **Devolver a la cola**, como hoy |
| El único número está en lista negra o es un número prohibido (C17) | No sale; se dice por qué |

- [ ] Ninguno de estos casos deja al encuestador con la pantalla trabada (es el defecto de C24: toda salida repinta).

**R25.5 — La ficha y la nota, a la vista mientras suena.** Como el disparo aplica también a las asignaciones del supervisor, que pueden traer una nota (C18), y a las agendas que otro encuestador dejó con una indicación, esa información tiene que estar visible y destacada durante el tono, no detrás de un clic.

- [ ] La nota del supervisor se muestra sin tener que abrir nada.
- [ ] **Colgar** funciona desde el primer segundo.

**P1**

**R25.6 — Que se note que salió sola.** Un aviso breve en la cabecera de la llamada la primera vez que le pasa en el turno, para que el encuestador no crea que se le disparó por error.

**R25.7 — La métrica del hueco.** En el tablero, el tiempo entre `caso_asignado` y `llamada_originada` en preview. Es lo que este pedido tiene que llevar a cero, y hoy no se mide.

**P2**

- Que el disparo se pueda apagar por encuestador, para alguien recién entrenado dentro de un estudio que lo tiene prendido.
- Que el encuestador pueda redirigir a otro teléfono del caso antes de que salga.

### Cómo se sabe que funcionó

- **Tiempo entre asignación y llamada**: hoy es lo que tarda el encuestador; con el disparo tiene que ser menos de un segundo.
- **Llamadas por encuestador por hora**: tiene que subir. Es la razón del pedido.
- **Contracara, y hay que mirarla**: que **no** caiga la proporción de completas sobre contactos. Si cae, el encuestador está hablando sin estar listo y el tiempo ganado se está pagando con entrevistas peores.

### Costo

Infraestructura: **cero**.

Telefonía: sí cambia, y conviene tenerlo dicho. El disparo no agrega llamadas por caso, pero sí llamadas por hora de sala, porque elimina el tiempo muerto. **El costo por completa no se mueve; el gasto por hora de operativo sube en la misma proporción que las llamadas.** Con celular uruguayo a US$0,3255 el minuto, una sala que pase de 20 a 26 llamadas por encuestador por hora gasta un 30 % más de telefonía en esa hora — contra más completas en el mismo tiempo, que es justamente lo que se busca. Vale la pena avisarle a quien mira el presupuesto del operativo, porque el salto se ve en la factura antes que en el informe.

## C26 — Devolver a la cola, parametrizable por estudio

### Qué pasa hoy

El botón **Devolver a la cola** está siempre, arriba a la derecha de la pantalla del caso, y llama a `invoke/servicios/estacion.py::saltar_caso`. Bajo el mismo botón conviven dos usos muy distintos:

| Uso | Motivo | Qué hace |
| --- | --- | --- |
| **Salida de emergencia** | «teléfono no discable» | C11 y la migración `0017` empujan `disponible_desde` unas horas y el caso queda en la lista de coordinación. No es un intento |
| **Salteo común** | `saltado` | El caso vuelve al pool sin más. Tampoco es un intento |

El segundo es el que permite elegir a quién llamar: el encuestador ve la ficha, el caso no le gusta y se lo saca de encima. **C25 no lo impide**: con el disparo automático puede devolverlo igual, solo que con la llamada ya saliendo.

### Decisiones tomadas

- El botón pasa a depender de un parámetro del estudio. Encendido, funciona como hoy; apagado, **el salteo común desaparece**.
- La salida de emergencia **no se pierde**: deja de ser un botón que el encuestador aprieta y pasa a ser automática. El sistema ya sabe cuándo un caso no tiene nada discable — `invoke.telefono_a_discar` no devuelve nada, o lo único que hay está en lista negra o es un número prohibido de C17 — así que lo saca de circulación él mismo, con el mismo efecto que hoy tiene ese motivo.
- **C27 no es la salida de emergencia.** El botón Interrumpir solo se habilita con una llamada en curso, así que no sirve para un caso que no se pudo discar.

### Requisitos

**P0**

**R26.1 — El parámetro.** Campo nuevo en `invoke.estudio`, booleano, «el encuestador puede devolver casos a la cola». Los estudios que ya existen quedan **encendidos**: el comportamiento de hoy no cambia solo.

**R26.2 — Apagado, el botón no está.** No se esconde ni se deshabilita: no se dibuja. Y la API lo hace cumplir — un `POST .../saltar` con motivo genérico en un estudio con el parámetro apagado se rechaza con 409, para que una pantalla vieja o una pestaña abierta de antes no lo saltee.

- [ ] Con el parámetro encendido, todo funciona como hoy.
- [ ] La liberación automática de R26.3 sigue funcionando con el parámetro apagado: no se bloquea por ser un `caso_liberado`.

**R26.3 — El caso no discable sale solo.** Cuando a un encuestador se le asigna un caso del que no se puede discar nada, el sistema lo libera sin esperar a que haga nada, con el mismo efecto que hoy tiene el motivo «teléfono no discable»: `disponible_desde` empujado y el caso en la lista de coordinación.

- [ ] El evento queda con autor `sistema`, no con el nombre del encuestador: nadie lo decidió.
- [ ] Al encuestador se le dice qué pasó y se le entrega el siguiente caso, sin que la pantalla quede trabada (C24).
- [ ] No cuenta como intento, igual que hoy.
- [ ] Vale con el parámetro encendido o apagado: es independiente.

**R26.4 — El supervisor ve los salteos.** Mientras el parámetro esté encendido, el supervisor tiene en la sala cuántos casos devolvió cada encuestador en el turno, con el filtro de C15. Apagar el parámetro para todo un estudio es un martillo; a veces alcanza con que se note quién lo usa de más.

**P1**

**R26.5 — El número en el tablero.** Salteos por encuestador y por estudio, para ver si el parámetro hace falta antes de prenderlo o apagarlo a ciegas.

**P2**

- Un tope de salteos por turno en lugar de un sí/no, para los estudios donde el salteo tiene algún uso legítimo pero no veinte veces por día.

### Pregunta abierta

**P-C26.** Con el parámetro apagado, ¿el salteo común desaparece del todo (lo escrito arriba) o sobrevive pidiendo un motivo de una lista corta, registrado con el nombre del encuestador?

El argumento a favor de la segunda: el encuestador que tiene una razón real — se da cuenta de que es un fax, el caso está duplicado — si no tiene salida termina llamando al pedo o clasificando algo falso para zafar, y eso ensucia los datos más de lo que ensuciaba el salteo. **Por defecto queda lo escrito**: desaparece. Equipos decide.

### Costo

Infraestructura: **cero**. Telefonía: sube un poco, porque los casos que antes se devolvían ahora se llaman. Es el efecto buscado.

## C27 — Botón Interrumpir

### Qué pasa hoy

La disposición ya existe. **«Interrumpida» es el código 7** de disposición de encuesta (`0002_diccionario.sql`): comportamiento 21, final, símbolo AAPOR `I`, efecto `cerrar`, pide motivo y es visible para el encuestador. Una interrumpida nunca cuenta como entrevista lograda; queda en la lista de parciales y solo un supervisor puede promoverla a Completa, caso por caso.

Lo que no existe es una forma rápida de llegar a ella. Hoy hay que abrir **Terminar y clasificar**, elegir teléfono **4 Contesta**, después encuesta **7 Interrumpida**, y recién ahí escribir el motivo. Son cuatro pasos en el peor momento posible: la persona ya se fue o está apurada, y el encuestador tiene que acertarle a dos desplegables.

### Decisiones tomadas

- El botón **solo se puede apretar con una llamada en curso**. Sin llamada queda deshabilitado.
- **No se toca el diccionario.** El botón es un atajo a la disposición 7, no una disposición nueva. Nada cambia en las fórmulas, en el mapeo AAPOR ni en la versión del diccionario de ningún estudio.
- **No es la salida de emergencia** para un caso que no se puede discar. Eso lo resuelve C26 con la liberación automática.

El límite de «solo con llamada en curso» no es burocracia: sin él, un caso al que nunca se llamó quedaría contado en «Elegibles sin entrevista», bajando la tasa de respuesta, y aparecería en la lista de parciales para promover a Completa — una entrevista que nunca existió.

### Requisitos

**P0**

**R27.1 — El botón.** En la vista del encuestador, junto a los controles de la llamada. Deshabilitado mientras no haya llamada en curso, con el motivo a la vista al pasar por encima: «Solo se puede interrumpir una entrevista en curso».

- [ ] La API lo vuelve a mirar: interrumpir sin llamada en curso se rechaza con 409 y lo dice, aunque la pantalla lo haya dejado pasar.
- [ ] Está disponible tanto si la entrevista ya arrancó como si la llamada está conectada y todavía no se abrió el cuestionario.

**R27.2 — Qué escribe.** Un intento clasificado con disposición de teléfono **4** y de encuesta **7**, exactamente como hoy por el camino largo. El motivo que la 7 ya exige se pide en el mismo diálogo, con dos partes:

- Una **lista corta de motivos frecuentes** — cortó, pidió que lo llamen después, no era el seleccionado, problema de audio, otro — que Equipos define. Hoy el motivo es texto libre y nada más, así que no se puede agrupar ni contar.
- Un campo de **observaciones libres**, para lo que no entra en la lista.

* [ ] Elegir «otro» exige escribir observaciones.
* [ ] Las respuestas que ya haya cargado se guardan, como en cualquier interrumpida: es una parcial.

**R27.3 — El caso sale de circulación.** La disposición 7 ya tiene efecto `cerrar`, así que esto no es código nuevo, es un criterio para verificar.

- [ ] Ningún encuestador vuelve a recibir ese caso.
- [ ] El encuestador que interrumpió pasa al siguiente caso sin trabarse.
- [ ] La llamada se corta sola: no queda abierta después de interrumpir.

**R27.4 — Sigue el camino de las parciales.** El caso queda en la lista de parciales del supervisor con sus observaciones a la vista, para promoverlo a Completa o dejarlo interrumpido. Ese circuito ya existe y no cambia.

- [ ] Las observaciones del encuestador se ven en esa lista sin tener que abrir el caso. Es lo que el supervisor necesita para decidir.

**P1**

**R27.5 — El motivo, contado.** En el tablero, interrumpidas por motivo. Si la mitad son «problema de audio», el problema no es de campo.

**P2**

- Un atajo de teclado, para no tener que buscar el botón con el mouse mientras se habla.

### Pregunta abierta

**P-C27.** La lista corta de motivos frecuentes la define Equipos. Por defecto va la de arriba. Conviene cerrarla antes de implementar: una vez que se empieza a contar por motivo, cambiar la lista parte las series.

### Costo

**Cero**, en infraestructura y en telefonía. Es un atajo a algo que ya se puede hacer.

## C28 — Botón Agendar

### Qué pasa hoy

Igual que con Interrumpir, la disposición existe y lo que falta es el acceso. **«Agendada» es el código 5** de disposición de encuesta: comportamiento 22, no final, símbolo AAPOR `NC`, efecto `agendar`, visible para el encuestador. Al elegirla, la pantalla despliega día, desde, hasta y la casilla **«Que la retome yo»**, y a partir de C23 también hard o soft.

Para llegar ahí hay que abrir **Terminar y clasificar**, elegir teléfono **4 Contesta**, después encuesta **5 Agendada**, y recién entonces aparecen los campos de la agenda. Agendar es de las cosas más frecuentes que hace un encuestador y está enterrada tres pasos adentro de un diálogo genérico.

Y hay una razón más: **ese botón genérico va a cambiar**. Sacar de ahí las dos salidas más usadas — interrumpir y agendar — antes de tocarlo deja menos cosas en juego cuando llegue ese cambio.

### Decisiones tomadas

- El botón **solo se puede apretar con una llamada en curso**, igual que C27. «Agendada» significa que alguien atendió y pidió que lo llamen después: es un contacto, y en el mapeo AAPOR cuenta como `NC`. Agendar sin haber llamado inventaría un contacto que no ocurrió y ensuciaría la tasa de respuesta igual que lo haría interrumpir sin llamada.
- **No se toca el diccionario.** Es un atajo a la disposición 5, no una disposición nueva.
- El diálogo es **el mismo** que hoy aparece dentro de clasificar, con los mismos campos. No se inventa una segunda forma de agendar que pueda quedar desincronizada.

### Requisitos

**P0**

**R28.1 — El botón.** En la vista del encuestador, junto a Interrumpir (C27). Deshabilitado mientras no haya llamada en curso, con el mismo tipo de aviso.

- [ ] La API lo vuelve a mirar: agendar sin llamada en curso se rechaza con 409.
- [ ] Está disponible tanto con la entrevista empezada como con la llamada conectada y el cuestionario sin abrir.

**R28.2 — Qué escribe.** Un intento clasificado con disposición de teléfono **4** y de encuesta **5**, exactamente lo que hoy produce el camino largo, con los campos de la agenda en el mismo diálogo:

- día, desde y hasta;
- **«Que la retome yo»**, con el comportamiento de C18;
- **hard o soft**, sin opción por defecto, con el comportamiento de C23.

* [ ] Las reglas de C18 y C23 se aplican igual que por el camino largo: misma exclusividad, mismo vencimiento, misma prioridad.
* [ ] Las respuestas ya cargadas se conservan, como en cualquier agendada.

**R28.3 — Después de agendar.** La llamada se corta sola y el encuestador pasa al siguiente caso, sin que la pantalla quede trabada (C24).

- [ ] El caso queda agendado y aparece en el listado de agendas de la sala (C18) con su clase.

**P1**

**R28.4 — Atajos de teclado** para Interrumpir y Agendar, que son las dos que se usan con la persona del otro lado esperando.

**P2**

- Un botón directo para rechazo, si al cambiar el diálogo genérico se ve que también hace falta.

### Una observación sobre el conjunto

C27 y C28 son el mismo movimiento: sacar las salidas frecuentes de adentro de un diálogo genérico y ponerlas como botones directos. Vale la pena implementarlas como **una fila de acciones directas** con un mecanismo compartido — cada botón declara su disposición de teléfono, su disposición de encuesta y qué campos pide — y no como dos botones escritos aparte. Así, cuando se decida cambiar **Terminar y clasificar**, agregar o sacar un botón de esa fila es una línea, y el cálculo de qué se habilita con llamada en curso vive en un solo lugar.

### Costo

**Cero**, en infraestructura y en telefonía. Es un atajo a algo que ya se puede hacer.

## C29 — La clasificación deja de ser un diálogo genérico

### Qué pasa hoy

Hay un solo botón, **Terminar y clasificar**, siempre disponible, que abre un diálogo con dos desplegables: «¿Qué pasó con la línea?» y «¿Qué pasó con el caso?». Los dos muestran todo el catálogo, en cualquier momento, sin importar si ese valor tiene sentido ahí.

Eso tiene tres problemas. El nombre no dice lo que hace — no siempre termina nada. Las opciones no corresponden al momento: ofrece calificar la encuesta de una llamada que todavía no se sabe si conectó. Y obliga a acertarle a dos desplegables largos con la persona del otro lado esperando.

### Lo que ya existe y no hay que reinventar

- **El sistema ya califica solo** las llamadas que no conectaron: ocupado, no contesta, fuera de servicio y contestador detectado. El diálogo ya lo dice en su texto de ayuda.
- **«Acepta» no es una disposición** y no hace falta que lo sea. Ese momento ya es el botón **Empezar encuesta**, que escribe el evento `encuesta_iniciada`, abre el cuestionario y no cierra nada.
- **La disposición 4 «Contesta» es la puerta.** En el diccionario tiene estado `habilita_encuesta`: sin ella no hay disposición de encuesta posible. El orden que pide este pedido — primero la línea, después la encuesta — es el que la base ya exige.
- **El final del cuestionario lo decide el cuestionario.** `motor.js` devuelve Completa por defecto, pero una regla de pantalla puede mandar a **Filtrada**, **No cumple condición** o **No aplica** según las respuestas.

### El flujo nuevo

Un botón por momento, y cada uno aparece solo cuando corresponde:

| Momento | Botón | Qué escribe |
| --- | --- | --- |
| Llamada conectada, sin calificar | **Calificar llamada** | Disposición de teléfono. Si el sistema ya la determinó, el botón no se habilita |
| Teléfono = 4 Contesta | **Calificar encuesta** | *Acepta* → arranca el cuestionario, sin disposición. *No es un hogar*, *Rechazada* o *No cumple condición* → disposición de encuesta y el caso se cierra |
| Cuestionario en curso | **Agendar** (C28) y **Interrumpir** (C27) | Disposiciones 5 y 7 |
| Fin del cuestionario | **Terminar encuesta** | La disposición que decidió el cuestionario |

**Calificar encuesta desaparece** en cuanto el encuestador elige *Acepta*: a partir de ahí las salidas son Agendar, Interrumpir y Terminar encuesta.

### Requisitos

**P0**

**R29.1 — Calificar llamada.** Botón que ofrece **solo** las disposiciones de teléfono que un encuestador puede determinar con la llamada conectada: 4 Contesta, 5 No volver a llamar, 9 Contestador telefónico verificado y 8 Desconectado. Las que el sistema registra por su cuenta no se ofrecen.

- [ ] Deshabilitado cuando el sistema ya determinó la disposición: en power y predictivo, con la llamada originada por el pacer y el detector de contestador diciendo que atendió una persona. Ahí queda 4 puesta y el encuestador no decide nada.
- [ ] En preview, con el encuestador en la línea y sin detector, el botón queda habilitado: nadie más puede distinguir una persona de un contestador.
- [ ] Una disposición distinta de 4 cierra el intento ahí mismo, sin pedir disposición de encuesta.
- [ ] Deshabilitado sin llamada en curso, como C27 y C28, y la API lo vuelve a mirar.

**R29.2 — Calificar encuesta.** Aparece solo con disposición de teléfono 4 ya registrada. Cuatro salidas:

| Salida | Qué pasa |
| --- | --- |
| **Acepta** | Escribe `encuesta_iniciada` y abre el cuestionario. No escribe disposición de encuesta: la entrevista recién empieza |
| **No es un hogar** | Disposición 22, cierra el caso |
| **Rechazada** | Disposición 4, cierra el caso |
| **No cumple condición** | Disposición 8, cierra el caso |

- [ ] Después de *Acepta* el botón no vuelve a aparecer en ese intento.
- [ ] Las tres salidas que cierran piden motivo si la disposición lo exige, como hoy.

**R29.3 — Terminar encuesta.** Al final del cuestionario, un botón que cierra el caso con **la disposición que el cuestionario determinó**, no con Completa fija. El botón dice cuál es: «Terminar como Completa», «Terminar como Filtrada».

- [ ] Un cuestionario con una pregunta de filtro que manda a Filtrada cierra como Filtrada, no como Completa.
- [ ] Sigue estando la opción de volver a la última pantalla antes de confirmar, como hoy.
- [ ] Una disposición de comportamiento 21 sigue pidiendo motivo, y no con un `prompt()` del navegador como hoy.

**R29.4 — El diálogo genérico se va.** **Terminar y clasificar** deja de existir. No queda un camino paralelo que permita escribir una disposición que el momento no habilita.

- [ ] **Pausa al terminar**, que hoy vive en el panel de la llamada, sigue funcionando con todas las salidas nuevas. Era lo que resolvía «Clasificar y pausa».
- [ ] Toda salida repinta la pantalla: ninguna deja el cuestionario colgado con el caso ya cerrado (C24).

**R29.5 — Una sola fila de acciones.** Los botones de C27, C28 y C29 son la misma fila, con un mecanismo compartido: cada acción declara qué disposiciones escribe, en qué momento se habilita y qué campos pide. El cálculo de qué está habilitado vive en un solo lugar.

**P1**

**R29.6 — Atajos de teclado** para las salidas frecuentes.

**R29.7 — Que el momento se vea.** Un indicador de en qué paso está el intento, para que el encuestador nuevo entienda por qué un botón no está.

**P2**

- Que las salidas de **Calificar encuesta** salgan de la configuración del estudio y no de una lista fija, para operativos que usen disposiciones extendidas.

### Preguntas abiertas

**P-C29.** ¿El detector de contestador alcanza para poner 4 sin preguntar, o se exige además que el encuestador no la cambie? Por defecto queda lo escrito: con el detector diciendo persona, 4 va puesta y el botón no se habilita. Si Equipos quiere poder corregirla, es un botón habilitado que la reabre, y conviene decidirlo antes.

**P-C29b.** ¿Qué pasa si el encuestador se equivoca y califica la línea mal — pone 9 Contestador y era una persona? Hoy el intento queda cerrado y el caso vuelve al pool por la regla de reintento. Si hace falta deshacer, es otro pedido.

### Costo

**Cero**, en infraestructura y en telefonía.

## C30 — El nombre de la muestra en la ficha

### Qué pasa hoy

La ficha del contacto arma el identificador, las propiedades de guía, el estrato, los intentos, la agenda, los teléfonos y el historial (`invoke/servicios/muestra.py`, función que devuelve el caso). Nunca trae `invoke.guia.nombre`. El encuestador no tiene forma de saber de qué carga salió el caso que tiene en la mano.

Importa cuando un estudio trabaja varias cargas a la vez — una muestra principal y un refuerzo, o tandas de distintas fuentes — porque el guión y la forma de presentarse pueden no ser los mismos.

### Decisión

Se rotula **Muestra**, no «Guía». En INVOKE la palabra significa dos cosas: la carga (`invoke.guia`, con su semilla y su prioridad) y las propiedades que vinieron con ella (`propiedad_guia`, `{guia.clave}` en el cuestionario). Poner «Guía: Montevideo abril» arriba de una lista de propiedades que también se llaman de guía confunde a quien recién entra.

### Requisitos

**P0**

**R30.1 — El dato en la ficha.** El nombre de la carga de la que salió el caso, como una fila más de la ficha, rotulada **Muestra**.

- [ ] Aparece en los cuatro modos de discado.
- [ ] Un caso fuera de marco creado desde el puesto muestra la carga de su caso origen, que es de la que heredó todo lo demás.

**P1**

**R30.2 — Filtrar por muestra.** En los listados que ya tienen filtros (C15) — muestra cargada, agendas, parciales — poder filtrar por carga. Es el complemento natural: si el dato sirve para saber de dónde salió un caso, sirve para mirar una carga entera.

### Costo

**Cero**.

## C31 — Notas del caso

### Qué pasa hoy

No existe el concepto. Hay tres cosas que **parecen** notas y son otra cosa:

| Lo que se ve | Qué es en realidad | Cuánto dura |
| --- | --- | --- |
| La nota destacada del supervisor en la ficha | El campo `nota` del evento `caso_reservado` (C18, hasta 200 caracteres) | Desaparece cuando vence la reserva |
| La línea gris debajo de cada intento del historial | El `motivo` de la disposición de encuesta de esa llamada | Queda, pero atada a ese intento |
| Las observaciones de C27 al interrumpir | Lo mismo: el motivo de la disposición 7 | Igual |

Toda nota de hoy cuelga de un intento o de una reserva. Ninguna existe por sí sola, así que no se puede armar «ver las notas del caso» juntando lo que hay. Un caso trabajado por cuatro encuestadores en tres semanas no tiene dónde acumular lo que se fue aprendiendo de él.

### Decisiones tomadas

- **Una sola cosa: la nota del caso.** Evento propio, acumulativa, con autor y fecha. Nunca se pisa ni se edita, igual que todo hecho en el sistema (ADR-002).
- **Se escribe en cualquier momento** mientras el encuestador tenga el caso abierto, no solo al agendar. El campo en el diálogo de agenda queda como atajo y escribe la misma nota.
- **Las ven todos los encuestadores** a quienes les llegue el caso, además de supervisión y coordinación.
- **Salen en las exportaciones** del estudio.
- **La ventana de lectura** es antes de llamar, o durante el tono si la llamada salió sola (C25).
- **La nota del supervisor deja de desaparecer.** Hoy se muestra solo mientras viva la reserva y después se pierde de vista, aunque el hecho siga en el log. Pasa a ser una nota más del hilo, con su autor y su fecha. Lo único que sigue atado a la reserva viva es el **cartel destacado** arriba de la ficha: eso es una instrucción para esta asignación, y una instrucción vieja mostrada como actual confunde más de lo que ayuda.

### Requisitos

**P0**

**R31.1 — La nota es un hecho.** Un evento nuevo sobre el caso, con el texto, quién la escribió, cuándo, y la llamada en curso si la había. No se edita ni se borra.

- [ ] `reconstruir_caso_estado` no se ve afectada: la nota no cambia el estado del caso, solo se agrega a su historia.
- [ ] Una nota vacía o de espacios se rechaza.

**R31.2 — Dónde se escribe.** Desde el panel de notas, en cualquier momento mientras el caso esté abierto; y desde el diálogo de agenda (C28), donde el campo es un atajo que escribe exactamente la misma nota.

- [ ] Agendar con nota deja **una** nota, no dos registros distintos.
- [ ] Agendar sin escribir nada no deja nota.

**R31.3 — El panel.** Una sección en la pantalla del encuestador con la historia del caso en orden, mezclando tres fuentes: las notas de C31, los motivos de las disposiciones de cada intento y las notas que dejó el supervisor al asignar el caso, que ya no desaparecen al vencer la reserva. Cada línea con autor y fecha.

- [ ] Los motivos siguen viviendo donde viven hoy: el panel los lee, no los mueve. Los reportes no cambian.
- [ ] Si el caso no tiene nada, el panel lo dice en una línea y no ocupa lugar.

**R31.4 — Legible en el tiempo que hay.** La nota más reciente se ve **sin desplegar nada**, con un contador de cuántas hay. El resto queda a un clic.

- [ ] Con disparo automático (C25), el panel ya está en pantalla cuando empieza el tono: no hay que abrir nada para leer la última nota mientras suena.
- [ ] Sin disparo automático, se lee antes de apretar Llamar, como el resto de la ficha.

**R31.5 — Quién las ve.** Cualquier encuestador que reciba el caso, más supervisión y coordinación. No hay notas privadas en esta versión.

**R31.6 — En la exportación.** Las notas salen en la exportación de datos del estudio, con autor y fecha. **La pantalla de exportación lo dice antes de generar el archivo**: son texto libre escrito por la sala, y quien exporta tiene que saber que van adentro, sobre todo si el archivo va a un cliente.

**R31.7 — Para qué sirve, dicho en la pantalla.** Una línea junto al campo: lo que ayuda a conseguir la entrevista — cuándo llamar, por quién preguntar, qué pasó la vez anterior — y no lo que la persona contó durante la encuesta, que va en las respuestas. No es un recordatorio legal: es que un campo libre sin una línea que lo encuadre se llena de cualquier cosa, y después eso queda para siempre y sale exportado.

**P1**

**R31.8 — Las notas en los listados de la sala.** Que el supervisor vea en el listado de agendas (C18) y en el de parciales si el caso tiene notas, y pueda abrirlas sin entrar al caso.

**R31.9 — Buscar por nota.** Filtro de texto sobre las notas en los listados que ya tienen filtros (C15). Sirve para encontrar «llamar después de las 19» en una muestra entera.

**P2**

- Notas de supervisión que el encuestador no vea.
- Marcar una nota como importante para que quede siempre arriba, por encima del orden cronológico.

### Preguntas abiertas

**P-C31.** Largo máximo de la nota. La del supervisor (C18) son 200 caracteres, que para «preguntar por Marta, trabaja hasta las 19» alcanza justo. Por defecto queda **500** para la nota del caso, y los 200 del supervisor sin tocar. Si Equipos prefiere un solo número para los dos, se unifica antes de implementar.

### Costo

**Cero** en infraestructura. El único crecimiento es de texto en la tabla de eventos, que es despreciable frente a las grabaciones.

## C32 — Descarga del detalle de llamadas

### Qué pasa hoy

Los datos están y el permiso también. Lo que falta es la puerta.

|  | Estado |
| --- | --- |
| La vista `invoke.cdr_compat` | Existe desde la migración `0008`. Una fila por llamada, con fecha, campaña, agente, número, duración, disposiciones, intentos por franja, estrato y tipo de marcador |
| El endpoint `GET /api/cdr` | Existe. Acepta `estudio`, `desde` y `hasta`, y ya está abierto a **supervisor**, administrador e investigador |
| La pantalla | **No existe.** Ningún archivo de `web/js` menciona ese endpoint |
| El archivo | **No existe.** La respuesta es JSON, no un archivo descargable |
| Los límites | Tope de **5000 filas** y ventana por defecto de 7 días: suficiente para alimentar un tablero, insuficiente para bajarse un mes de operativo |

Así que un supervisor no tiene forma de llegar al detalle de llamadas desde la aplicación.

### La trampa

La migración `0008` dice, en su encabezado:

> CRITERIO DE RETIRO: esta vista y el tablero viejo se retiran juntos el día que no quede ningún estudio corriendo en la solución anterior. No se mantiene por inercia. Se deriva del log de eventos; no es fuente de verdad de nada.

Esa vista existe para que el tablero de productividad viejo siga leyendo lo de siempre, y está hecha para morir. Colgarle una pantalla de supervisión la vuelve permanente por la puerta de atrás: el día que se quiera retirar, va a haber supervisores usándola todos los días.

Además arrastra convenciones del sistema viejo que a alguien que no lo conoce no le dicen nada: las dos disposiciones en un mismo campo separadas por barra, y los códigos sin equivalencia como `SIN_EQUIVALENTE:<código>`.

### Decisión

La descarga ofrece **dos formatos**, y el que manda es el propio:

- **Detalle de llamadas de INVOKE 2** (por defecto): una fila por llamada con el vocabulario del sistema — las dos disposiciones en columnas separadas, con su código y su etiqueta. Se construye del log de eventos y no depende de `cdr_compat`, así que le sobrevive.
- **Compatible con el CDR viejo** (mientras la vista exista): la forma exacta de `cdr_compat`, para quien tenga que alimentar el tablero anterior o una planilla armada sobre esas columnas. La pantalla dice, en una línea, que es un formato de transición.

### Requisitos

**P0**

**R32.1 — La pantalla.** En la consola de supervisión, armar el pedido con: **rango de fechas** (obligatorio), estudio, encuestador, disposición de teléfono, disposición de encuesta y modo de discado. Los filtros de C15.

- [ ] Antes de confirmar se ve cuántas llamadas entran y cuánto va a pesar el archivo.
- [ ] Un pedido sin resultados no se puede confirmar.

**R32.2 — El archivo.** CSV con encabezado, codificado en UTF-8 con BOM para que Excel en castellano no rompa los acentos, y separador acorde. Ese detalle es la diferencia entre un archivo que se usa y uno que el supervisor abre, ve mal y descarta.

- [ ] El nombre del archivo dice estudio y rango de fechas.
- [ ] Las fechas salen en la zona horaria del estudio, no en UTC.

**R32.3 — Sin tope artificial.** El límite de 5000 filas no aplica a la descarga. Para pedidos grandes se reutiliza el mecanismo de trabajo en segundo plano de **C20**: el archivo se arma en el bucket y el supervisor recibe un enlace de 24 horas.

- [ ] Por debajo de un umbral que Claude Code define, la descarga es directa y no pasa por el bucket.
- [ ] El endpoint `GET /api/cdr` conserva su tope: ese lo usa el tablero y no es esto.

**R32.4 — Quién puede.** Supervisores, administradores e investigadores, solo de los estudios a los que tienen acceso. Es el mismo criterio que el endpoint ya aplica.

**R32.5 — Queda registrado.** Quién descargó qué y con qué filtro, como en C20. Un detalle de llamadas lleva números de teléfono de personas.

**P1**

**R32.6 — Ver antes de bajar.** Las primeras filas en pantalla, para confirmar que el filtro es el que se quería antes de generar el archivo entero.

**R32.7 — El formato viejo avisa su fecha.** Cuando se elija el formato compatible, la pantalla dice que se retira junto con el tablero anterior. Es la forma de que el criterio de retiro de la `0008` no se olvide.

**P2**

- Descarga programada que deje el archivo en un bucket o lo mande por correo al cierre de cada día de operativo.

### Pregunta abierta

**P-C32.** ¿Para qué se baja el CDR hoy en Equipos? Si es para el tablero de productividad que ya existe sobre el CDR de uContact, el formato compatible es lo que importa y el propio es un extra. Si es para análisis caso por caso, es al revés. La respuesta cambia cuál de los dos formatos se construye primero.

### Costo

Infraestructura: **cero** para la descarga directa. Para los pedidos grandes, el mismo costo marginal de C20: unos centavos de cómputo y el egreso del bucket a US$0,19 por GiB. Un CSV de un mes de operativo son unos pocos megabytes, así que el egreso es despreciable — nada que ver con las grabaciones.

## C33 — Documento: selección de casos y modos de discado

> Este pedido es para el repositorio, no para el sistema. No hay código que desplegar.

### Por qué hace falta

El orden en que se elige el próximo caso está escrito en SQL repartido en ocho migraciones, y cada una reemplaza funciones de la anterior con `CREATE OR REPLACE`. Para saber cuál manda hay que seguir la cadena hasta el final: `0006` → `0010` → `0012` → `0019` → `0021` → `0023` → `0024` → `0026`.

Eso tiene un costo concreto y ya medido: preguntas como «¿el orden de los casos es aleatorio o secuencial?» o «¿qué hace exactamente el power?» exigen leer cinco archivos antes de poder contestarlas. Lo mismo le va a pasar a cualquiera — persona o modelo — que entre al repositorio dentro de seis meses, y a cualquier coordinador que tenga que explicarle a un cliente por qué un caso salió cuando salió.

Y hay un segundo motivo, menos obvio: el orden de selección es una **decisión metodológica**, no un detalle de implementación. Qué proporción de frescos contra reintentos, cómo se aleatoriza la muestra, cuándo se abandona un caso: todo eso afecta la representatividad y hoy no está escrito en ningún lado donde un investigador lo pueda leer.

### El documento

`docs/Selección de casos y modos de discado — INVOKE 2.md`, con el nombre en la forma de los documentos conceptuales del repositorio (`Diccionario de disposiciones`, `Fórmulas de reporte`, `Política de casos fuera de marco`).

Escrito para dos lectores a la vez, en ese orden: **primero en castellano llano**, para que coordinación y supervisión entiendan qué pasa y puedan explicarlo; y **en cada sección, al final, la referencia técnica** — qué función y qué migración lo definen — para quien va a tocar el código. No un anexo técnico aparte, que nadie lee.

### Requisitos

**P0**

**R33.1 — El orden de selección, paso por paso.** Los siete pasos de `invoke.asignar_caso` tal como quedaron después de C23, más el pool. Para cada paso: qué casos entran, cómo se ordenan entre sí, y qué lo deja afuera.

- [ ] Dice explícitamente que una reserva personal va antes que toda agenda general, y que una hard va antes que toda soft.
- [ ] Explica qué pasa cuando dos encuestadores piden caso al mismo tiempo (`FOR UPDATE SKIP LOCKED`), que es la pregunta que siempre aparece.

**R33.2 — Los filtros que recortan antes del orden.** Lo que saca un caso del conjunto, cada uno con su efecto: caso inactivo, ya asignado, `disponible_desde` futuro, sin teléfono discable, número en lista negra o prohibido (C17), guía desactivada, cuota de pool llena (C21), estudio completo.

**R33.3 — El azar: qué se sortea y cuándo.** La parte que más se malentiende.

- [ ] La semilla se sortea **una vez, al cargar la guía**, y queda guardada en el evento `muestra_cargada`.
- [ ] El orden de cada caso sale de `md5(semilla, posición)` y **no cambia nunca** (hay un disparador que lo impide).
- [ ] La misma guía con la misma semilla da exactamente el mismo orden: el recorrido de una muestra es reproducible y auditable.
- [ ] Lo **único** que se sortea en vivo es si el próximo caso sale del montón de frescos o del de reintentos, una vez por pedido, con probabilidad `proporcion_frescos`.
- [ ] Dice por qué con pocos casos el orden parece no ser aleatorio: con tres casos hay una chance en seis de que la permutación sorteada coincida con el orden del archivo.

**R33.4 — La prioridad entre guías.** Que las guías se recorren por `prioridad` descendente y se agota una antes de pasar a la siguiente; no se mezclan.

**R33.5 — Los cinco modos de discado.** La escalera de C25, de menos a más agresiva: manual, preview, preview con disparo automático, power y predictivo. Para cada uno: quién origina la llamada, cuándo el caso queda en manos del encuestador, si hay riesgo de abandono y qué parámetros del estudio lo gobiernan.

- [ ] La matemática del power, escrita: `objetivo = piso(disponibles × n)` y `a_originar = objetivo − en_curso`.
- [ ] De dónde sale `n`: con `ajuste_automático` encendido, `n = 1 / tasa de contacto` de la franja, acotado entre 1 y `n_maximo`; apagado, `n_inicial` fijo. Con sus valores por defecto: 1,5 y 3,0.
- [ ] El lazo del predictivo: baja rápido (×0,75) cuando el abandono real supera el objetivo, sube lento (+0,05) cuando hay agentes ociosos más de 15 segundos, y cae a power con menos de `min_agentes_predictivo` disponibles.
- [ ] Qué cuenta como «agente disponible»: con audio conectado y **sin caso**.

**R33.6 — Ejemplos trabajados, con números.** No descripciones: casos concretos que se puedan seguir con un lápiz.

| Ejemplo | Qué muestra |
| --- | --- |
| Una guía de 5 casos, con su semilla y el orden que da | Que el orden es fijo y reproducible |
| Un encuestador con una reserva hard propia y una agenda general más cercana | Que la suya gana |
| Un estudio en power con 6 disponibles y 35 % de contacto | Que `n` queda en 2,86 y se mantienen 17 llamadas en el aire |
| El mismo estudio cuando el abandono se va al 5 % | Cómo el lazo lo baja y en cuántos pasos |
| Un caso cuya cuota se llenó mientras estaba agendado | Que desde C21 ya no se entrega |

**R33.7 — Diagramas en Mermaid**, que es lo que ya usan los documentos del repositorio.

- [ ] El árbol de decisión de `asignar_caso`, de los siete pasos al pool.
- [ ] La diferencia entre preview, power y predictivo en una línea de tiempo: cuándo sale la llamada y cuándo aparece el encuestador.
- [ ] El lazo de control del predictivo.

**R33.8 — Trazabilidad.** El encabezado dice contra qué commit y qué migración se escribió, y cada sección cierra nombrando la función que la define. Sin eso, el documento no se puede verificar y en un año nadie sabe si todavía es cierto.

**R33.9 — Que no se desactualice en silencio.** Un test que falle si el documento nombra una función que ya no existe en las migraciones, en la línea de `tests/test_despliegue_doc.py`. No prueba que lo que dice sea verdad, pero atrapa el caso más común: alguien renombra o reemplaza una función y el documento queda hablando de algo que no está.

- [ ] `docs/despliegue.md` o el índice de documentos lo enlaza, para que se encuentre.

**P1**

**R33.10 — Qué tocar para cambiar cada cosa.** Una tabla corta al final: «si querés más frescos, esto», «si querés menos abandono, esto», «si un estudio no tiene que respetar agendas, esto». Convierte el documento en algo que un coordinador usa, no solo que lee.

**P2**

- Un capítulo del manual que resuma esto en media página para el encuestador, que no necesita el detalle pero sí saber por qué le llega el caso que le llega.

### Advertencia

Un documento que describe comportamiento se desactualiza solo, sin avisar, y entonces es peor que no tenerlo: alguien lo lee y actúa sobre algo que ya no es cierto. R33.8 y R33.9 son el mínimo para que eso no pase en silencio. Si alguna vez el documento y el código discrepan, **manda el código**, y conviene que el propio documento lo diga en su primera línea.

### Costo

**Cero.** Es documentación: no agrega infraestructura, no se despliega y no toca la base.
