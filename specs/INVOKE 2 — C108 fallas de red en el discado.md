# INVOKE 2 — C108 fallas de red en el discado

Dec 31, 2026 · @Equipos

## Problema y cómo funciona hoy

Cuando una llamada no se completa por una falla de la red o del tránsito, INVOKE la clasifica como Ocupado o como Desconectado. Así trata como malo un número que funciona: gasta el tope del caso, lo reprograma mal y puede activar un sustituto o un suplente. C108 crea la disposición «Falla de red telefónica», que es transitoria, no gasta el tope y avisa si el tronco se cae. Lo verificado está en `main`.

**Cómo clasifica hoy.** Cuando nadie atiende, la causa Q.850 de la red decide la disposición de teléfono (`_CAUSAS` en `invoke/dominio/telefonia.py`):

| Causa Q.850 | Significado | Disposición hoy |
| --- | --- | --- |
| 34 | Sin circuito disponible | 3 Ocupado |
| 38 | Red fuera de servicio | 8 Desconectado |
| 41 | Falla temporaria | 8 Desconectado |
| 42 | Congestión del equipo de conmutación | 3 Ocupado |

**Lo que eso arrastra**, según el diccionario (`0002`, `0037`):

- 3 Ocupado y 8 Desconectado **cuentan como intento**: una caída del tronco gasta el tope de los casos sin haber llamado a nadie.
- 8 Desconectado **activa el sustituto** en el diccionario v1, y «número fuera de servicio» es una condición de suplente en C93: un caso con un número bueno puede terminar reemplazado.
- La reprogramación no corresponde: Desconectado espera 180 minutos, y Ocupado vuelve en 30 a la misma franja.
- En los indicadores AAPOR casi no cambia, porque 3, 6, 7 y 8 son todos de elegibilidad desconocida (`UD`). Pero la contactabilidad y el detalle de llamadas muestran como «desconectado» lo que fue una falla de la red.

**El caso que lo destapó.** En la prueba del tronco de Antel, una llamada a un celular que funciona volvió con `503 Service Unavailable` y `Reason: Q.850;cause=41`. INVOKE la habría clasificado como 8 Desconectado.

**Lo que dice Antel**, en su respuesta del 31/12: el `503` indica que un elemento intermedio o la red no puede cursar el intento en ese momento; conviene tratarlo distinto de los errores finales, como `404` o `486`, y mirar la causa del encabezado `Reason`, que es más precisa que el código SIP solo.

## Objetivos, no objetivos e historias de usuario

**Objetivos**

1. Ninguna llamada que falló por la red queda clasificada como Ocupado o Desconectado.
2. Una falla de red no gasta el tope de intentos del caso ni activa sustitutos o suplentes.
3. Si el tronco se cae, la supervisión se entera en minutos, no al ver la muestra gastada.

**No objetivos**

- **Cambiar la traducción del resto de las causas.** 1, 17, 18, 19, 20, 21, 22, 27 y 28 siguen como hoy.
- **Hacer configurable la tabla de causas** desde Administración. Queda para más adelante (P2).
- **Pausar el discador automáticamente** ante una caída. El aviso lo decide una persona.

**Historias de usuario**

- Como supervisor, quiero que una llamada que no salió por una falla de la red figure como «Falla de red telefónica», para no confundirla con un número malo.
- Como responsable del estudio, quiero que las fallas de red no gasten intentos ni activen suplentes, para no perder casos buenos por un problema del operador.
- Como supervisor, quiero ver un aviso en la sala y en Observabilidad cuando muchas llamadas fallan por la red, para avisar a sistemas y al operador.

## Requisitos P0

### R108.1 La disposición «Falla de red telefónica», en la versión 3 del diccionario

Una migración publica la versión 3 del diccionario, basada en la 2, con una disposición de teléfono nueva, igual que la `0037` publicó la 2. Las versiones publicadas no se tocan (R80.8). Los estudios nuevos arrancan en la 3 (R80.2).

| Campo | Valor |
| --- | --- |
| Código | 33 |
| Etiqueta | Falla de red telefónica |
| Comportamiento | 20 Termina |
| Estado | Reintentable |
| Cuenta como intento | No |
| Símbolo (fórmulas) | `UD`, elegibilidad desconocida, como 3, 6, 7 y 8 |
| Activa sustituto | No |
| Visible para el encuestador | No: la pone solo el sistema |
| Equivalente en el CDR del sistema anterior | Ninguno (`sin_equivalente`) |

Regla de reintento por defecto (`regla_reintento_defecto`, versión 3): espera 30 minutos, tope 5 por caso, ventana «cualquiera». Se ajusta por estudio como cualquier regla.

- Los documentos `docs/Diccionario de disposiciones — INVOKE 2.md` y `docs/Fórmulas de reporte y mapeo AAPOR — INVOKE 2.md` se actualizan en el mismo PR, con su test (`tests/test_formulas.py`), como exige el `CLAUDE.md` del repositorio.
- En C93, «Falla de red telefónica» no se ofrece como condición de suplente.

Criterios de aceptación:

- [ ] Un estudio creado después del despliegue tiene la versión 3 y la disposición 33.
- [ ] Las versiones 1 y 2 quedan iguales: un test compara sus filas antes y después.
- [ ] La 33 no aparece entre las disposiciones que el encuestador puede elegir.

### R108.2 Las causas de red van a «Falla de red telefónica»

En `disposicion_por_fin` (`telefonia.py`), las causas Q.850 34, 38, 41 y 42 dan:

- **33 Falla de red** telefónica si la versión del diccionario del estudio la tiene;
- **6 No contesta** si no la tiene (estudios en curso en la versión 1 o 2, cuya versión no cambia una vez activados, regla 12).

Criterios de aceptación:

- [ ] Ejemplo: en un estudio en la versión 3, una llamada que termina con causa 41 queda como 33 Falla de red telefónica.
- [ ] El mismo caso en un estudio en la versión 2 queda como 6 No contesta, no como 8 Desconectado.
- [ ] Las causas 1, 17, 18, 19, 20, 21, 22, 27 y 28 se clasifican igual que antes.
- [ ] Los motores gemelos no se tocan; si la traducción tiene una copia en JS o en SQL, se cambia en las dos y en su batería.

### R108.3 No gasta el tope del caso, pero tiene uno propio

- Una 33 **no suma** a los intentos del caso ni a los intentos por franja.
- **Sí suma** a su propio contador por disposición (`intentos_por_disposicion`), para que rija el tope de su regla: con 5 fallas de red, el caso se cierra con el motivo `tope_disposicion`, como hoy cualquier tope por disposición.
- No activa sustituto ni suplente.

Criterios de aceptación:

- [ ] Ejemplo: un caso con 2 intentos recibe tres fallas de red seguidas. Sigue con 2 intentos y queda reprogramado a los 30 minutos.
- [ ] La quinta falla de red del caso lo cierra con `tope_disposicion`.
- [ ] Ninguna 33 activa un sustituto ni un suplente, aunque el estudio tenga condiciones de suplente.

### R108.4 La cadena de secundarios de C105

En la cadena de discado automático de C105 (R105.3), **33 Falla de red** telefónica también hace pasar al número siguiente, igual que 3, 6, 7, 8, 9 y 31.

### R108.5 Aviso de caída del tronco

- Si en los últimos 10 minutos hay al menos 20 llamadas originadas y más del 20 % terminó en una causa de red (34, 38, 41 o 42), aparece un aviso en **Observabilidad** y un cartel en la **sala de supervisión**: «Más del 20 % de las llamadas de los últimos 10 minutos fallan por la red del operador. Revisá el tronco antes de seguir».
- El aviso se va solo cuando el porcentaje baja del umbral.
- La ventana de 10 minutos, el mínimo de 20 llamadas y el umbral del 20 % son parámetros del sistema en Administración → Telefonía.
- No pausa el discador: lo decide la supervisión.
- Mientras el aviso está activo, queda un evento de inicio y uno de fin, con el porcentaje, para verlo después.

Criterios de aceptación:

- [ ] Ejemplo: 30 llamadas en 10 minutos, 9 con causa 41 (30 %): aparece el aviso. Cuando baja a 4 de 30 (13 %), se va.
- [ ] Con 10 llamadas, aunque las 10 fallen, no hay aviso: no se llegó al mínimo.

### R108.6 La causa Q.850 de cada llamada, en detalle

Hoy la causa se guarda (`causa` en el evento `llamada_finalizada`, que `ari` escribe en `services/ari/traductor.py`) y el detalle de llamadas la exporta como número solo, en la columna `causa_fin`. El texto de la causa hoy solo aparece en el diálogo **Probar** de Telefonía (`causa_texto`). C108 la muestra completa donde se mira una llamada:

- Una tabla única de causas Q.850 con su texto en castellano, que usan todos los lugares de abajo: por ejemplo, «41 Falla temporaria», «34 Sin circuito disponible», «17 Usuario ocupado», «1 Número no asignado». Una causa que no está en la tabla se muestra con su número y «causa no descripta».
- **Detalle de llamadas (C32):** suma la columna `causa_texto` al lado de `causa_fin`.
- **Ficha del caso:** cada intento del historial muestra la causa con su texto cuando la llamada no se conectó.
- **Auditoría de caso y de estudio (C102 y C103):** la descripción de la disposición automática incluye la causa, por ejemplo «Disposición de teléfono: 33 Falla de red telefónica (causa 41, Falla temporaria)».
- **El evento de la disposición automática** guarda la causa, como hoy (`datos.causa`), y ahora también su texto.

Criterios de aceptación:

- [ ] La exportación del detalle de llamadas trae `causa_fin = 41` y `causa_texto = Falla temporaria` para una llamada con causa 41.
- [ ] La ficha del caso muestra «causa 41, Falla temporaria» en ese intento.
- [ ] Un test verifica que cada causa de `_CAUSAS` y las cuatro de red tienen texto en la tabla.

## P1, P2 y decisiones tomadas

**P1, si entra en la misma entrega**

- Guardar también el código SIP final de la llamada (por ejemplo `503`), cuando Asterisk lo tenga, junto a la causa Q.850, y mostrarlo en el detalle de llamadas.
- En el tablero, la cantidad de fallas de red telefónica por día.

**P2, fuera de esta entrega**

- Hacer editable desde Administración la tabla que traduce cada causa a una disposición.
- Que el aviso de caída pueda, si se elige, pausar el discador automático.

**Decisiones tomadas.** El documento no tiene preguntas abiertas: todas se definieron con Equipos antes de cerrarlo.

| Tema | Decisión |
| --- | --- |
| Cómo se clasifican | Disposición nueva 33 «Falla de red telefónica», en la versión 3 del diccionario |
| Qué causas | Q.850 34, 38, 41 y 42 |
| Tope | No cuenta como intento; tiene tope propio por caso, 5 de arranque, en su regla de reintento |
| Sustitutos y suplentes | No los activa |
| Estudios en curso (versión 1 o 2) | Las causas de red pasan a 6 No contesta, porque su versión no cambia |
| Regla de reintento por defecto | 30 minutos, tope 5, ventana «cualquiera» |
| Quién la pone | Solo el sistema; el encuestador no la elige |
| Cadena de C105 | También hace pasar al número siguiente |
| Aviso de caída | Más del 20 % de fallas de red en 10 minutos, con al menos 20 llamadas; avisa, no pausa |
| Causa Q.850 | Se muestra con su número y su texto en el detalle de llamadas, la ficha y la auditoría |

## Costo, métricas y despliegue

**Costo: US$0 de infraestructura.** Es código y una versión nueva del diccionario. El efecto en la factura de Antel es a favor: un tronco caído deja de gastar la muestra, y las llamadas que no se cursan no se cobran.

**Métricas de éxito**

- Cero llamadas con causa 34, 38, 41 o 42 clasificadas como 3 Ocupado u 8 Desconectado después del despliegue (consulta sobre los eventos).
- Cero sustitutos o suplentes activados por una falla de red.
- Ante una caída real del tronco, el aviso aparece en menos de 10 minutos.

**Despliegue**

- Una migración nueva a continuación de la última aplicada: la versión 3 del diccionario con la disposición 33 y su regla por defecto, los parámetros del aviso, la tabla de textos de causas y los tipos de evento nuevos. Los GRANT nuevos van a `db/accesos_esperados.txt` (regla 5).
- Cambian `invoke/dominio/telefonia.py` y `services/ari`, la proyección de casos (que una 33 no sume intentos), el detalle de llamadas, la ficha, la auditoría, Observabilidad y la sala.
- Los documentos del diccionario y de fórmulas, con su test, en el mismo PR.
- Pruebas automáticas para cada criterio de aceptación, con los ejemplos de este documento.
- Claude Code entrega `docs/DESPLIEGUE - C108 fallas de red en el discado.md` con los comandos completos: conexión a cada máquina, variables de entorno y en qué máquina corre cada bloque, numerados y en orden. La suma a `GUIAS` en `tests/test_despliegue_doc.py` y en `scripts/verificar_despliegues.py` (regla 14).
- Reinicia `ari`, así que corta las llamadas en curso: fuera de horario. Conviene aplicarlo **antes del corte a Antel**, para que las primeras fallas del tronco nuevo ya se clasifiquen bien.
