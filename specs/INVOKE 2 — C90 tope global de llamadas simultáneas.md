# C90 tope global de llamadas simultáneas

Dec 23, 2026 · @Equipos

Un solo número, configurable desde administración, que limita cuántas llamadas puede tener INVOKE en curso al mismo tiempo en todos los estudios juntos. Surge de la migración al tronco de Antel, que tiene 30 canales.

## El problema

El tronco de Antel da **30 canales simultáneos**. Es un techo duro: la llamada 31 no entra, y Antel la rechaza por falta de circuitos.

INVOKE hoy no sabe que ese techo existe. El pacer apunta a `agentes_disponibles × N`, con `n_maximo` 3,0 por omisión, así que con **diez encuestadores ya puede pedir las 30**. Con doce pide 36. Nada se lo impide: **no hay ningún tope de llamadas en curso en ninguna parte del sistema**.

### Por qué importa más de lo que parece

El problema no es que se pierdan llamadas. Es que **los rechazos entran al diccionario como si fueran resultados**.

Una llamada que Antel rechaza por falta de circuitos vuelve con un código SIP que INVOKE interpreta y convierte en disposición de teléfono. Al caso le queda un intento gastado y una disposición que no dice nada del respondente: dice algo de nuestra capacidad. Si eso pasa cien veces en un operativo, **las tasas AAPOR quedan contaminadas** y no hay forma de limpiarlas después, porque el evento ya está escrito y el registro de eventos es inmutable.

### Y el pacer no es el único que disca

El encuestador que aprieta **Llamar** en un caso preview también ocupa un canal, y esa llamada **no pasa por el pacer**. Lo mismo el rediscado manual y cualquier otro camino que termine en una originación.

Por eso un tope puesto adentro del pacer se saltea solo: taparía la mitad del problema y dejaría la otra mitad abierta, con la agravante de que la mitad que queda abierta es la que no se puede predecir.

### Por qué global y no por estudio

La restricción es del **tronco**, que es uno solo y está compartido entre todos los estudios. Tres estudios con tope de 15 cada uno igual suman 45.

Un tope por estudio resuelve un problema distinto — que un estudio no se coma los canales de otro — que hoy no tenemos, porque el piloto corre de a un operativo por vez. El que sí tenemos es el techo del tronco, y a ese le corresponde **un solo número para todo INVOKE**.

## Los requisitos

**R90.1 — Un parámetro global del sistema.** Hoy no existe dónde guardar algo que no sea por estudio: toda la configuración de INVOKE cuelga de `invoke.estudio`. Hace falta una tabla chica de parámetros globales, con su migración, su invariante y su auditoría. El primer parámetro es `max_llamadas_simultaneas`, entero positivo, **valor inicial 30**.

La tabla se crea pensando en que va a tener más filas más adelante, pero este pedido agrega **una sola**. No se migra nada que hoy viva en el estudio.

**R90.2 — Se configura desde Administración.** Un campo numérico, visible y editable solo para el rol administrador, con un texto al lado que explique qué es: la cantidad de canales que da el tronco contratado. Cambiarlo queda auditado como cualquier otro cambio de configuración, con quién y cuándo.

El cambio **tiene efecto inmediato**, sin reiniciar nada. Si se baja el número por debajo de las llamadas que hay en curso, las que ya están no se cortan: simplemente no se origina ninguna más hasta que bajen.

**R90.3 — Lo hace cumplir la base, no la aplicación.** La verificación va dentro de `invoke.tg_evento_validar_discado()`, el disparador `BEFORE INSERT` sobre `invoke.evento` que ya corre para cada `llamada_originada` y que ya decide si un número se puede discar.

Esto no es una preferencia de estilo: es la **regla 3**. Un tope que viva en el pacer o en la sala lo saltea el primer camino que no pase por ahí, y ya sabemos que hay por lo menos dos. En el disparador, el pacer y el discado manual quedan cubiertos por el mismo código y no hay forma de originar una llamada sin pasar por la validación.

**R90.4 — El conteo son las llamadas sin finalizar, en todo el sistema.** `SELECT count(*) FROM invoke.llamada WHERE finalizada_en IS NULL`, sin filtrar por estudio. Es exactamente lo que ya usa la pantalla de observabilidad para mostrar las llamadas en curso, así que no se inventa una definición nueva: el número que corta es el mismo que el supervisor ve en pantalla.

La consulta corre una vez por originación. Necesita índice sobre `finalizada_en` si no lo tiene ya.

**R90.5 — Sin reserva: el primero que llega.** No hay cupo apartado para el discado manual. Todos los caminos compiten por los mismos canales y el tope es uno solo.

Esto tiene una consecuencia que conviene tener presente: **en predictivo, el pacer va a ganar casi siempre**, porque dispara en ráfagas y el encuestador aprieta Llamar de a una. Si en campo molesta, la reserva es un cambio chico y posterior; se decidió no construirla ahora para no agregar un segundo número que configurar antes de saber si hace falta.

**R90.6 — Cuando se rechaza un discado manual, el encuestador conserva el caso.** El mensaje dice que **no hay canales libres** y que vuelva a intentar en unos segundos. No es un error del sistema ni culpa del número, y el texto tiene que dejarlo claro.

Y sobre todo: **no se gasta intento, no se escribe disposición y no se escribe evento**. El rechazo no es un hecho del caso — nunca hubo llamada — así que no entra al registro de eventos. El caso sigue reservado al mismo encuestador, en el mismo estado, como si no hubiera apretado nada.

**R90.7 — El pacer descuenta antes de pedir.** El rechazo de la base es la red de seguridad, no el mecanismo normal. Antes de originar, el pacer resta las llamadas en curso **globales** de su objetivo, igual que ya hace con las del estudio.

Un pacer que choca treinta veces por minuto contra el tope funciona, pero desperdicia trabajo y llena los registros de excepciones que no son excepciones. Si el pacer descuenta bien, el disparador no debería rechazarlo casi nunca.

**R90.8 — Observabilidad muestra el uso contra el tope.** En la pantalla de observabilidad, al lado de las llamadas en curso, el tope vigente: *18 / 30*. Y un contador de cuántas originaciones rechazó el tope en la última hora.

Ese contador es lo que dice si el número está bien puesto. Si rechaza seguido, o falta capacidad o sobra `n_maximo`.

## Las dos trampas

Un tope es fácil de escribir y fácil de equivocar. Estas dos hay que resolverlas en el diseño, no descubrirlas en producción.

### Trampa 1: las llamadas huérfanas estrangulan el conteo

El conteo son las filas de `invoke.llamada` con `finalizada_en IS NULL`. Eso supone que **toda llamada que empieza termina**, y no siempre es cierto.

Si `ari` se cae, si la instancia de Cloud Run se recicla, o si se pierde el enlace con Asterisk mientras hay llamadas en vuelo, esas llamadas **nunca reciben su `finalizada_en`**. La fila queda abierta para siempre.

Hoy eso es apenas una suciedad en la pantalla de observabilidad. **Con un tope pasa a ser una bomba de tiempo**: el contador sube y no baja nunca. Treinta huérfanas y INVOKE deja de discar del todo, convencido de que el tronco está lleno cuando no hay ni una llamada activa.

Y el síntoma es el peor posible: **no es un error, es un silencio**. No hay excepción, no hay alerta, no hay nada roto a la vista. Simplemente el pacer no disca y nadie entiende por qué.

Hay que ser honestos sobre esto: **el tope introduce una forma de romper que hoy no existe**. Por eso la válvula no es opcional.

**R90.9 — El conteo ignora las llamadas originadas hace más de dos horas.** Una entrevista telefónica larga llega a cuarenta minutos; dos horas deja tres veces de margen y sigue atrapando cualquier huérfana real. Por debajo de eso se corre el riesgo contrario: descontar llamadas que de verdad están en curso y sobrevender el tronco.

El umbral va en la misma tabla de parámetros globales, por si hay que moverlo sin desplegar.

**R90.10 — Las huérfanas se muestran, no se esconden.** Observabilidad muestra cuántas llamadas están siendo ignoradas por antigüedad. Si ese número no es cero, algo se rompió, y la válvula está tapando el síntoma mientras la causa sigue ahí.

Limpiar o cerrar esas filas es otro pedido. Acá solo se trata de que el tope no se cuelgue por su culpa, y de que quede visible que existen.

### Trampa 2: sin reserva, el predictivo le gana al encuestador

Está decidido que no hay reserva — el primero que llega se queda con el canal — pero la consecuencia hay que dejarla escrita.

El pacer y el encuestador no compiten en igualdad de condiciones. El pacer **dispara ráfagas** cada vez que corre su ciclo; el encuestador aprieta Llamar **de a una**, cuando le toca. Si el tronco está al borde, el que se come el rechazo es casi siempre el encuestador, que es justamente el que tiene una persona esperando del otro lado y un caso abierto en pantalla.

Se acepta porque el piloto corre con poca gente y porque agregar una reserva ahora significa un segundo número que configurar y explicar, antes de saber si hace falta. Pero la decisión hay que poder revisarla con datos, no con impresiones.

**R90.11 — El contador de rechazos separa automático de manual.** El contador de R90.8 se parte en dos: rechazos al pacer y rechazos al discado manual.

Ese segundo número es el que decide si la reserva hace falta. Si se mantiene cerca de cero, la decisión fue correcta. Si crece, es evidencia concreta para construir la reserva — y para saber de cuántos canales tiene que ser.

## Criterios de aceptación

Todos en `tests/test_c90.py`, salvo donde se indique.

### El parámetro

1. Después de la migración existe la tabla de parámetros globales con `max_llamadas_simultaneas` = 30 y el umbral de huérfanas en 120 minutos. — `test_r90_1_la_migracion_siembra_los_parametros`
2. La tabla rechaza un tope en cero o negativo. — `test_r90_1_el_tope_no_puede_ser_cero_ni_negativo`
3. `invoke_app` puede leer el parámetro pero no escribirlo. — `test_r90_1_invoke_app_no_escribe_parametros`
4. Un administrador cambia el tope desde Administración y queda registrado quién y cuándo. — `test_r90_2_el_cambio_queda_auditado`
5. Un supervisor y un encuestador no ven el campo. — `test_r90_2_solo_el_administrador_ve_el_campo`
6. Bajar el tope por debajo de las llamadas en curso **no corta ninguna llamada**; solo impide originar nuevas. — `test_r90_2_bajar_el_tope_no_corta_llamadas`

### El tope

7. Con el tope en N y N llamadas sin finalizar, insertar un `llamada_originada` falla. — `test_r90_3_en_el_tope_no_se_origina`
8. Con N−1, el mismo insert pasa. — `test_r90_3_bajo_el_tope_se_origina`
9. Las llamadas de **estudios distintos cuentan juntas**: dos estudios con N/2 llamadas cada uno llegan al tope. — `test_r90_4_el_conteo_es_global`
10. Una llamada con `finalizada_en` cargado no cuenta. — `test_r90_4_las_finalizadas_no_cuentan`
11. Una llamada originada hace más de dos horas y sin finalizar **no cuenta**, y con el umbral movido a diez minutos esa misma llamada deja de contar a los diez. — `test_r90_9_las_huerfanas_no_cuentan`, `test_r90_9_el_umbral_es_configurable`

### El rechazo

12. Rechazado un discado manual, **el caso sigue reservado al mismo encuestador y en el mismo estado**. — `test_r90_6_el_encuestador_conserva_el_caso`
13. El rechazo **no escribe ningún evento**, no gasta intento y no deja disposición. — `test_r90_6_el_rechazo_no_escribe_evento`
14. El mensaje al encuestador dice que no hay canales libres y que reintente; no dice «error» ni nombra al número. — `test_r90_6_el_mensaje_habla_de_canales`
15. Reintentar unos segundos después, con un canal liberado, funciona sin recargar la pantalla. — `test_r90_6_el_reintento_funciona`

### El pacer

16. Con el tope alcanzado, el pacer **no intenta** originar: descuenta antes y pide cero. — `test_r90_7_el_pacer_descuenta_el_global`
17. Con la mitad del tope ocupada por otro estudio, el objetivo del pacer se recorta a lo que queda. — `test_r90_7_el_pacer_respeta_lo_que_ocupan_otros`

### Observabilidad

18. La pantalla muestra **en curso / tope** con el tope vigente. — `test_r90_8_muestra_el_uso_contra_el_tope`
19. Muestra cuántas llamadas están siendo ignoradas por antigüedad, y muestra cero cuando no hay. — `test_r90_10_muestra_las_huerfanas`
20. Muestra los rechazos de la última hora **separados en automático y manual**. — `test_r90_11_los_rechazos_se_separan_por_origen`

## Despliegue

### Lo que toca

| Pieza | Qué cambia |
| --- | --- |
| Migración | Tabla de parámetros globales, índice sobre `finalizada_en`, y `CREATE OR REPLACE` de `invoke.tg_evento_validar_discado()` |
| Cloud Function `api` | Leer y escribir el parámetro, traducir el rechazo de la base a una respuesta que la sala entienda |
| Cloud Run `ari` | Manejar el rechazo al originar sin que explote el servicio |
| Cloud Run `pacer` | Descontar las llamadas en curso globales (R90.7) |
| Hosting | Campo en Administración, contadores en Observabilidad, mensaje en la estación |

Como cualquier cambio desplegado, va con su `docs/DESPLIEGUE - tope global de llamadas simultáneas.md`, agregado a `GUIAS` en `tests/test_despliegue_doc.py` **y** en `scripts/verificar_despliegues.py` (regla 14).

### Sobre qué versión de la función se escribe

C64 reescribió `invoke.tg_evento_validar_discado()` en la migración `0033`, y esa migración **ya está aplicada** — el repositorio va por `0041`. Así que no hay nada que esperar: C90 se puede implementar ya.

Lo que sí importa es **sobre qué versión se escribe**. C90 hace `CREATE OR REPLACE` de esa función conservando todo lo que C64 dejó adentro: la lista de números que nunca se discan, el tipo habilitado por estudio y el filtro de lo que el pacer puede discar. Si se la reescribe desde la versión vieja de `0021`, se pierden las reglas por estudio **sin que falle ningún test del tope**, porque el test del tope pasaría igual.

La migración del tronco de Antel **no entra en esta cuenta**. Cambia la columna `cadena` de `invoke.tipo_numero` — las plantillas de discado, el `0` del celular — y eso es un `UPDATE` de datos, no un reemplazo de la función. C90 y Antel son independientes: pueden ir en cualquier orden, o en paralelo. Lo único que no pueden compartir es el número de migración.

### El orden de los pasos, y por qué importa

Entre que la migración entra y el pacer se actualiza hay una ventana en la que el pacer no sabe que el tope existe y la base ya lo aplica. El pacer va a recibir rechazos que no espera, y eso puede dejarlo en bucle de error.

La forma de evitarlo es sencilla: **la migración siembra el tope en un valor alto** — 200, por ejemplo — que no corta nada. Recién cuando están los cuatro servicios desplegados se baja a 30 desde Administración, que es un cambio sin despliegue y reversible en diez segundos.

1. Migración, con el tope sembrado en 200.
2. Cloud Function `api`.
3. Imágenes de `pacer` y `ari`, y despliegue de los dos servicios de Cloud Run.
4. Hosting.
5. Verificar que Observabilidad muestra *en curso / 200*.
6. Bajar el tope a 30 desde Administración.

Hay que **reiniciar `pacer` y `ari` después de la migración** aunque no cambiaran de imagen: reemplazar una función que ya está en planes cacheados es el origen conocido del `cached plan must not change result type`. El paso 3 ya los reinicia; si por algún motivo no se redesplegaran, hay que forzarlo igual.

### Costo

**Cero.** Una tabla de una fila, una consulta de conteo por originación sobre un índice, y una pantalla. No agrega infraestructura ni tráfico.

Lo que sí ahorra, y no es menor, son las llamadas rechazadas por falta de circuitos que hoy se pagarían como intentos y ensuciarían el diccionario.

## Decisiones tomadas

Este documento no deja preguntas abiertas. Lo que se discutió quedó resuelto acá, con el motivo, para que no se vuelva a decidir durante la implementación.

| Decisión | Por qué |
| --- | --- |
| El tope es **global**, no por estudio | La restricción es el tronco, que está compartido. Tres topes de 15 suman 45 |
| Lo hace cumplir **la base**, no el pacer | El discado manual no pasa por el pacer y también ocupa canales (regla 3) |
| **Sin reserva** para el discado manual | Primero que llega. Agregar un segundo número antes de saber si hace falta complica sin evidencia |
| Rechazado un manual, **el encuestador conserva el caso** | Nunca hubo llamada: no es un hecho del caso, no gasta intento y no escribe evento |
| Valor inicial **30** | Los canales contratados, sin colchón. Si Antel rechaza por circuitos, es que pasó otra cosa |
| Umbral de huérfanas **120 minutos**, configurable | Tres veces la entrevista más larga. Más corto arriesga descontar llamadas vivas |
| La migración siembra **200**, se baja a 30 después | Evita que el pacer reciba rechazos que todavía no sabe manejar |
| C90 se escribe sobre **la función que dejó C64** | La 0033 ya está aplicada: C90 hace CREATE OR REPLACE conservando sus reglas. Antel es independiente |

### Lo que queda explícitamente fuera

**Cerrar o limpiar las llamadas huérfanas.** Acá solo se las ignora para el conteo y se las muestra. Arreglar la causa — que `ari` no cierre sus llamadas al caerse — es un pedido aparte y más grande.

**Un tope por estudio.** Resuelve que un estudio no se coma los canales de otro, que hoy no pasa porque corre un operativo por vez. Cuando haya operativos en paralelo vuelve a tener sentido, y el parámetro global ya le deja el lugar.

**La reserva de canales para el discado manual.** Depende de lo que muestre el contador de R90.11. Si los rechazos manuales crecen, se construye entonces, con el número que los datos indiquen.

**Bajar `n_maximo` a 2,0 en los estudios del piloto.** No es código: es configuración, y conviene hacerla igual. El tope evita el desastre; el N bien puesto evita que el pacer choque contra él treinta veces por minuto.
