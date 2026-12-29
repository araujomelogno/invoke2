# INVOKE 2 — C104 liquidación de los encuestadores

Dec 28, 2026 · @Equipos

## Problema y qué existe hoy

Los encuestadores cobran por completas, con sobreprecios por antigüedad e idiomas, y los fijos tienen un mínimo diario. Hoy ese cálculo se hace fuera de INVOKE. C104 lo calcula dentro del sistema, desde los mismos eventos que cuentan las completas y las horas, y lo muestra en la sala, mes por mes y con cierre. Lo verificado está en `main`, en `e41d65f`.

| Dato | ¿Existe? | Dónde |
| --- | --- | --- |
| Quién clasificó una completa y cuándo | Sí | Evento `disposicion_encuesta` con código 3 (C), con `participante_id` y `ocurrido_en` |
| Completas corregidas o promovidas después | Sí | Correcciones de C60 (`origen: 'reclasificacion'`, `0031`) y promociones de parciales (`origen: 'promocion'`, `0004`) |
| Horas logueadas por encuestador y día, sumando estudios | Sí | `invoke.inactividad_por_dia` (C99, `0045`): tiempo logueado, asignado e inactivo, cortado en la medianoche de la zona del sistema (`INVOKE_TZ`) |
| Valor del caso por estudio | No | — |
| Fijo o variable, sobreprecio por antigüedad y por idiomas | No | `invoke.usuario` solo tiene nombre, correo, roles y activo |
| Jornal mínimo, jornal mínimo calificado, estudio calificado y horas mínimas de semana y de fin de semana | No | — |

## Objetivos y no objetivos

**Objetivos**

1. La liquidación de producción de un mes sale del sistema en minutos, para todos los encuestadores, sin planillas aparte.
2. Cada peso se explica: por encuestador, día por día y estudio por estudio, con las completas, los sobreprecios, las horas y el complemento.
3. Un mes cerrado no cambia salvo que administración lo reabra, con motivo. Lo que se corrige después del cierre entra como ajuste en el mes siguiente, con su motivo.
4. Un cambio de valor, sobreprecio o condición no altera los días anteriores al cambio.

**No objetivos**

- **El sueldo legal.** C104 calcula lo que se debe por producción. Los aportes, el IRPF, el aguinaldo, la licencia y el recibo siguen en la liquidación contable. La pantalla y el archivo lo dicen.
- **Pagar.** No hay transferencias ni integración bancaria.
- **Que el encuestador vea su liquidación.** Queda para más adelante (P2).
- **Otros conceptos de pago** (premios, descuentos, viáticos). Solo completas, sobreprecios, complemento y ajustes.

## Historias de usuario

- Como administrador, quiero cargar el valor del caso de cada estudio, y que si lo cambio a mitad de mes los días anteriores sigan con el valor viejo.
- Como administrador, quiero marcar a cada encuestador como fijo o variable y cargarle sus sobreprecios por antigüedad y por idiomas, con la fecha desde la que rigen.
- Como administrador, quiero configurar el jornal mínimo, el jornal mínimo calificado y las horas mínimas de semana y de fin de semana, y marcar qué estudios son calificados.
- Como supervisor, quiero ver desde la sala cuánto lleva cobrado cada encuestador en el mes y por qué, y descargarlo.
- Como administrador, quiero cerrar el mes para que no cambie más, y que lo que se corrija después aparezca como ajuste en el mes siguiente.

**Casos borde**

- Un encuestador trabajó en dos estudios el mismo día: el complemento se calcula con lo que hizo en los dos. Si uno de los dos es calificado, rige el jornal mínimo calificado.
- Un estudio tiene completas pero no tiene valor cargado: se marca, y el mes no se puede cerrar hasta cargarlo.
- Una completa la clasificó como tal un supervisor (corrección o promoción): se acredita al encuestador que hizo la entrevista.
- Un fijo pasa a variable el día 15: del 1 al 14 tiene mínimo, del 15 en adelante no.

## La regla de cálculo

Cada día de cada encuestador se liquida con los valores vigentes ese día. El mes es la suma de sus días, más los ajustes.

1. **Completas del día.** Las disposiciones de encuesta 3 (C) vigentes cuyo intento es de ese encuestador y ese día, en la zona del sistema (`INVOKE_TZ`), de todos los estudios. Incluye las completas fuera de marco y las que vinieron de una corrección o una promoción; el día es el de la entrevista.
2. **Por casos.** Para cada estudio: completas × valor del caso del estudio × (1 + % antigüedad + % idiomas). Los sobreprecios se suman entre sí, no se multiplican.
3. **Complemento**, solo si ese día el encuestador es fijo:
   - horas del día = tiempo logueado de `inactividad_por_dia` (C99), con los tramos inactivos incluidos; el jornal mínimo del día es el jornal mínimo calificado si ese día tuvo tiempo logueado, por poco que sea, en algún estudio calificado (el `logueado_s` por estudio de `inactividad_por_dia`); si no, el jornal mínimo;
   - si horas ≥ mínimo de horas (de semana de lunes a viernes, de fin de semana sábado y domingo; los feriados siguen el día en que caen) y por casos < jornal mínimo del día, complemento = jornal mínimo del día − por casos;
   - si no, complemento = 0.
4. **Total del día** = por casos + complemento, en pesos con dos decimales, redondeado al centavo por día.

**Ejemplo.** Ana es fija, con 10 % de antigüedad y 5 % de idiomas. Jornal mínimo $1.200; horas mínimas: 4 h de semana y 3 h de fin de semana. Estudio A vale $200 por caso y estudio B, $150.

| Día | Completas | Por casos | Horas logueadas | Complemento | Total del día |
| --- | --- | --- | --- | --- | --- |
| Lunes | 3 en A, 1 en B | (600 + 150) × 1,15 = $862,50 | 5 h | $337,50 | $1.200,00 |
| Martes | 2 en A | 400 × 1,15 = $460,00 | 3 h 30 min | $0 (no llegó a 4 h) | $460,00 |
| Sábado | 0 | $0 | 3 h | $1.200,00 | $1.200,00 |
| Domingo | 6 en A | 1.200 × 1,15 = $1.380,00 | 4 h | $0 (superó el mínimo) | $1.380,00 |

Si Ana fuera variable, cobraría solo la columna «Por casos». Si el estudio B fuera calificado, con un jornal mínimo calificado de $1.500, el lunes regiría ese jornal porque trabajó en B: complemento $637,50 y total $1.500,00. Los otros días, en que solo trabajó en A, siguen con el jornal mínimo común.

## Requisitos P0

### R104.1 Configuración con vigencia

Todo valor que entra en la cuenta se guarda con la fecha desde la que rige. Cambiarlo agrega una vigencia nueva; nunca pisa la anterior. Cada cambio queda como hecho, con quién y cuándo (regla 2).

| Dónde | Valor | Quién lo carga |
| --- | --- | --- |
| Estudio (pantalla del estudio) | Valor del caso completo, en pesos; si es calificado (sí o no) | Administración |
| Encuestador (Administración → Usuarios) | Fijo o variable; % de sobreprecio por antigüedad; % de sobreprecio por idiomas | Administración |
| Sistema (Administración → parámetros) | Jornal mínimo y jornal mínimo calificado, en pesos; horas mínimas de lunes a viernes; horas mínimas de sábado y domingo | Administración |

Criterios de aceptación:

- [ ] Cada pantalla muestra el valor vigente y el historial (desde, valor, quién).
- [ ] Una vigencia nueva puede empezar hoy o en una fecha futura; no en un día de un mes cerrado.
- [ ] Un encuestador sin configurar se liquida como variable y sin sobreprecios, y la pantalla lo marca «Sin condición cargada».
- [ ] Los porcentajes van de 0 a 100 con hasta dos decimales; los montos, en pesos con dos decimales.

### R104.2 El cálculo vive en la base

La regla de la sección anterior es una función de la base (regla 3), que lee los eventos y las vigencias, y que usan la pantalla, la descarga y el cierre. Ningún contador mutable (regla 2).

Criterios de aceptación:

- [ ] El ejemplo de Ana da exactamente esos montos en un test.
- [ ] Las horas son las de `inactividad_por_dia`; un test compara la columna de horas con el informe de inactividad de C99 para el mismo día.
- [ ] Una completa corregida a otro código (C60) deja de contar; una parcial promovida o una corrección a completa cuenta para el encuestador del intento, en el día de la entrevista.
- [ ] Un día sin completas y con las horas mínimas paga el jornal completo a un fijo: el calificado si tuvo tiempo logueado en un estudio calificado, si no el común. Un variable nunca tiene jornal, ni en un estudio calificado.

### R104.3 Pantalla en la sala

Desde la sala de supervisión, «Liquidación», con un selector de mes (por defecto, el actual).

- Una fila por encuestador con producción u horas en el mes: condición (fijo o variable), completas, por casos, complementos, ajustes y total.
- Al abrir una fila: el detalle día por día (completas por estudio, por casos, horas, mínimo de horas y jornal que aplicaron (común o calificado), complemento) y los ajustes con su motivo.
- Arriba, el estado del mes (abierto o cerrado) y los avisos: estudios con completas y sin valor, encuestadores sin condición.
- La leyenda «Liquidación de producción: no incluye aportes ni impuestos y no es un recibo de sueldo».

Criterios de aceptación:

- [ ] Un mes abierto se recalcula al abrir la pantalla: refleja las completas y correcciones hasta ese momento.
- [ ] La pantalla carga en menos de 5 segundos con 100 encuestadores y 30.000 completas en el mes.

### R104.4 Cierre del mes y ajustes

Administración cierra un mes. Al cerrarlo, se guardan sus líneas (por encuestador, día y estudio) en una tabla de hechos protegida como `invoke.respuesta` (inmutable), y queda el evento `liquidacion_cerrada` con quién y los totales.

- Un mes cerrado no se recalcula. Administración puede reabrirlo (ver abajo).
- Si después cambia algo que afecta un mes cerrado (una corrección o promoción de C60 sobre una entrevista de ese mes), la diferencia entre lo cerrado y lo que daría hoy entra como **ajuste** en el primer mes abierto, con su motivo. Ejemplo: «Corrección del caso 1234 del 12/11: completa → rechazo, −$230,00».
- Un ajuste puede ser negativo. Si el total de un mes da negativo, se muestra así; no se arrastra solo.

Criterios de aceptación:

- [ ] No se puede cerrar un mes si queda un estudio con completas y sin valor, ni si el mes anterior está abierto.
- [ ] El cierre pide confirmación con el total del mes y la cantidad de encuestadores.
- [ ] Ejemplo: se cierra noviembre; el 3 de diciembre se corrige una completa del 12 de noviembre. Noviembre no cambia; diciembre muestra el ajuste de ese encuestador.
- [ ] Los ajustes se calculan de nuevo mientras el mes donde caen está abierto, y quedan fijos cuando se cierra.

**Reabrir un mes.** Solo administración, con un motivo obligatorio, y solo el último mes cerrado: para reabrir octubre con noviembre cerrado, primero se reabre noviembre.

- Al reabrirlo, el mes vuelve a calcularse en vivo, como uno abierto.
- Los ajustes que ese mes había generado en el mes abierto siguiente desaparecen: el mes reabierto absorbe esos cambios.
- El cierre anterior no se borra: sus líneas quedan como historial, con el evento `liquidacion_reabierta` (quién, cuándo y motivo), y su descarga sigue disponible. Al volver a cerrarlo se guarda un cierre nuevo.

Criterios de aceptación:

- [ ] No se puede reabrir un mes si el siguiente está cerrado; el botón lo explica.
- [ ] Reabrir pide el motivo y muestra el total cerrado que se va a reabrir.
- [ ] Ejemplo: noviembre cerrado, diciembre abierto con un ajuste de −$230 que viene de noviembre. Se reabre noviembre: el ajuste desaparece de diciembre y noviembre muestra la corrección en su día.
- [ ] La pantalla del mes muestra su historial de cierres y reaperturas.

### R104.5 Descarga

- [ ] Un Excel con tres hojas: resumen por encuestador, detalle diario (encuestador, día, estudio, completas, valor, sobreprecios, por casos, horas, mínimo de horas, jornal (común o calificado), complemento) y ajustes. También el CSV del detalle.
- [ ] El nombre dice el mes y si está cerrado: `liquidacion_2026-12_abierta.xlsx`, `liquidacion_2026-11_cerrada.xlsx`.
- [ ] La primera hoja lleva la leyenda de R104.3.
- [ ] Cada descarga deja un evento con quién, qué mes y estado.

### R104.6 Acceso

| Rol | Ve y descarga | Configura valores y parámetros | Cierra el mes |
| --- | --- | --- | --- |
| Supervisor | Sí | No | No |
| Administrador | Sí | Sí | Sí |
| Investigador y encuestador | No | No | No |

- [ ] La base lo vuelve a mirar en cada función (regla 3); los GRANT nuevos van a `db/accesos_esperados.txt` (regla 5).

## P1, P2 y decisiones tomadas

**P1, si entra en la misma entrega**

- En la card del encuestador en la sala, lo que lleva cobrado en el mes (solo para supervisión y administración).
- Copiar el valor del caso al duplicar un estudio.

**P2, fuera de esta entrega**

- Que cada encuestador vea su propia liquidación.
- Otros conceptos: premios, descuentos, viáticos.
- Exportar en el formato que pida el estudio contable.

**Decisiones tomadas.** El documento no tiene preguntas abiertas: todas se definieron con Equipos antes de cerrarlo.

| Tema | Decisión |
| --- | --- |
| A quién se acredita una completa | Al encuestador del intento que la clasificó, aunque la corrección o la promoción la haga un supervisor |
| Día de una completa | El de la entrevista, en la zona del sistema (`INVOKE_TZ`) |
| Valores que cambian | Con vigencia: cada día se liquida con lo vigente ese día |
| Sobreprecios | Porcentuales, por encuestador, se suman entre sí y se aplican al valor del caso |
| Complemento y sobreprecios | El jornal se compara con lo cobrado por casos con sobreprecios. Estudio calificado: si ese día el fijo tuvo tiempo logueado, por poco que sea, en algún estudio calificado, rige el jornal mínimo calificado; alcanza solo a los fijos |
| Horas para el mínimo | Todo el tiempo logueado de C99, con los tramos inactivos incluidos |
| Feriados | Siguen el día en que caen: lunes a viernes, mínimo de semana; sábado y domingo, de fin de semana; no hay lista de feriados |
| Cierre | Mensual, por administración, en orden; lo posterior al cierre entra como ajuste. Administración puede reabrir el último mes cerrado, con motivo; el cierre anterior queda como historial |
| Acceso | Supervisión ve y descarga; administración configura y cierra |
| Moneda | Pesos uruguayos con dos decimales, redondeo al centavo por día |
| Alcance | Liquidación de producción; el sueldo legal sigue en la contabilidad |

## Costo, métricas y despliegue

**Costo: US$0 de infraestructura.** Son tablas chicas (vigencias y líneas de meses cerrados) y consultas sobre la base que ya está pagada. Un mes de 100 encuestadores en un estudio son unas 3.000 líneas (100 × 30 días): espacio despreciable en Cloud SQL. La descarga es directa, sin el trabajo en segundo plano.

**Métricas de éxito**

- El primer mes liquidado con C104 coincide con la liquidación hecha a mano, encuestador por encuestador; cada diferencia se explica por un error de la planilla o se corrige antes de cerrar.
- El cierre de un mes lleva menos de 30 minutos desde que se abre la pantalla.
- Las reaperturas son la excepción: cada una tiene su motivo registrado.

**Despliegue**

- Una migración nueva a continuación de la última aplicada: las tablas de vigencias, la tabla de líneas cerradas con la misma protección que `invoke.respuesta`, las funciones de cálculo y de acceso, y los tipos de evento nuevos (configuración, cierre y descarga). Los GRANT nuevos van a `db/accesos_esperados.txt` (regla 5).
- Pruebas automáticas para cada criterio de aceptación, con el ejemplo de Ana.
- Claude Code entrega `docs/DESPLIEGUE - C104 liquidación de los encuestadores.md` con los comandos completos: conexión a cada máquina, variables de entorno y en qué máquina corre cada bloque, numerados y en orden. La suma a `GUIAS` en `tests/test_despliegue_doc.py` y en `scripts/verificar_despliegues.py` (regla 14).
- No corta llamadas. Después de desplegar, administración carga los valores de los estudios en curso, las condiciones de los encuestadores y los parámetros, con vigencia desde el primer día del mes que se quiera liquidar.
