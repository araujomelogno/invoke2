# INVOKE 2 — C102 y C103 auditoría de caso y de estudio

Dec 28, 2026 · @Equipos

## Problema y qué existe hoy

Cuando un cliente, un encuestado o la propia supervisión pregunta qué pasó con un número o con un estudio, hoy no hay forma de responder con la historia completa. C102 suma la auditoría de un caso, que se busca por estudio y teléfono, y C103 la auditoría de un estudio. Las dos se descargan. Lo verificado está en `main`, en `e41d65f`.

**La materia prima ya existe.** Todo lo que pasa queda como una fila inmutable en `invoke.evento` (ADR-002): fecha y hora (`ocurrido_en`), estudio, caso, llamada, participante, autor y `datos`. El CHECK de la `0046` admite hoy **60 tipos**.

**Lo más parecido que hay:**

| Qué | Dónde | Por qué no alcanza |
| --- | --- | --- |
| Ficha del caso | `GET /api/casos/{id}`, `muestra.ficha_caso` | Muestra las últimas 30 llamadas con sus notas y correcciones. Es por llamada, no muestra asignaciones, reservas, liberaciones ni cierres, no busca por teléfono y no se descarga |
| Detalle de llamadas (C32) | `/api/detalle-llamadas/{id}/…`, `detalle_llamadas.py` | Es una fila por llamada; no incluye lo que no es una llamada |
| Búsqueda de casos de la sala (C18b) | `GET /api/supervision/estudios/{id}/casos` | Encuentra el caso, pero no muestra su historia |

**«Seleccionado del estudio» no es un evento propio**, pero se deduce de los que hay:

- En **preview, power y manual**: el `caso_asignado` a un encuestador (`estacion.py`).
- En **predictivo**: `reservar_casos_pacer` (`0042`) deja una `llamada_originada` todavía sin encuestador. El encuestador aparece recién con `llamada_conectada`.

**Acceso hoy:** los supervisores no tienen estudios asignados (solo se asignan encuestadores, `estudio_usuario`). Cualquier supervisor ve y descarga cualquier estudio, como en C32 (`puede_descargar_detalle`).

## Objetivos y no objetivos

**Objetivos**

1. Dado un estudio y un teléfono, la supervisión ve en menos de 3 segundos la historia completa de cada caso que tiene ese número, con fecha y hora de cada evento, y la descarga.
2. La supervisión descarga el registro de eventos de un estudio, filtrado por fechas, encuestador y tipo, en un archivo que se lee sin conocer el modelo de datos.
3. Toda consulta y toda descarga de auditoría queda registrada con quién la hizo.

**No objetivos**

- **Las respuestas del cuestionario.** La auditoría muestra qué pantallas se vieron, cuándo y cuánto tiempo, pero no los valores; las respuestas salen por la exportación de la base.
- **Asignar supervisores a estudios.** El acceso queda como hoy: todo supervisor y la administración acceden a todos los estudios.
- **Auditoría de todo el sistema** (varios estudios a la vez) y de lo que no es de un estudio, como las altas de usuarios.
- **Escuchar grabaciones desde la auditoría.** Siguen en su módulo.

## Historias de usuario

- Como supervisor, cuando una persona reclama que la llamaron demasiadas veces, quiero elegir el estudio, escribir su teléfono y ver cada llamada, quién la hizo y cómo se clasificó, para responder con datos.
- Como supervisor, quiero ver cuándo el caso salió del pool, a quién se le asignó, si se reservó, se liberó o se cerró por tope, para entender por qué se lo llamó o se lo dejó de llamar.
- Como supervisor, quiero descargar esa historia, para mandarla al cliente o archivarla.
- Como supervisor, quiero descargar todos los eventos operativos de un estudio en un rango de fechas, para auditar qué casos tomó cada encuestador y cómo los clasificó.
- Como administrador, quiero saber quién consultó o descargó auditorías, porque contienen datos personales.

**Casos borde**

- El número está en más de un caso del estudio (duplicado, suplente, fuera de marco): se listan todos.
- El número no está en la muestra, pero se lo llamó (por ejemplo, un número que el encuestador agregó al caso): igual se encuentra por las llamadas.
- El número está escrito con otro formato (con 0, con +598, con espacios): se busca normalizado.

## Base común a C102 y C103

### R102.1 Cada evento, en palabras

Una sola función traduce cada evento a una fila legible, y la usan las dos auditorías, en pantalla y en el archivo. La traducción vive en la base o en Python, a criterio de Claude Code, pero en un solo lugar.

| Columna | Contenido |
| --- | --- |
| fecha, hora | `ocurrido_en` en la zona horaria del estudio, con segundos |
| caso, identificador | El caso y su identificador de la muestra |
| numero | El número discado, en los eventos de una llamada |
| evento | El tipo técnico (`caso_asignado`) |
| descripcion | El evento en palabras, con sus datos: «Seleccionado del estudio por el discador predictivo», «Asignado a Ana Pérez», «Disposición de teléfono: 6 No contesta», «Cerrado: tope de intentos», «Pantalla S\_SUC, 42 s» |
| encuestador | El encuestador del evento, si lo hay |
| autor | Quién lo hizo si no fue el encuestador: un supervisor, la administración, `sistema` o `pacer` |
| llamada | El identificador de la llamada, si lo hay |
| detalle | `datos` del evento tal cual, en JSON, para quien necesite el dato crudo |

**«Seleccionado del estudio»** se muestra en: el `caso_asignado` («Seleccionado del estudio y asignado a Ana Pérez», o «Asignado por el supervisor Juan Gómez» si vino de la sala) y la `llamada_originada` del pacer («Seleccionado del estudio por el discador predictivo»).

### R102.2 Eventos operativos y técnicos

Cada uno de los 60 tipos queda clasificado como operativo o técnico.

| Grupo | Tipos |
| --- | --- |
| Operativos | `muestra_cargada`, `caso_creado`, `telefono_agregado`, `caso_asignado`, `caso_liberado`, `caso_reservado`, `reserva_liberada`, `reagendada`, `llamada_originada`, `llamada_atendida`, `amd_resultado`, `llamada_conectada`, `llamada_abandonada`, `llamada_descartada`, `llamada_finalizada`, `disposicion_telefono`, `reclasificacion_amd`, `encuesta_iniciada`, `pantalla`, `aviso_confirmado`, `disposicion_encuesta`, `respuesta_descartada`, `cuota_excedida`, `discado_prohibido`, `caso_nota`, `caso_cerrado`, `suplente_activado`, `lista_negra_reporte`, `lista_negra_validada`, `lista_negra_descartada`, `lista_negra_baja`, `sesion_iniciada`, `sesion_finalizada`, `inactividad_iniciada`, `inactividad_terminada`, `escucha_iniciada`, `escucha_finalizada`, `estudio_modificado`, `guia_activada`, `guia_desactivada`, `cuestionario_importado`, `limpieza_fuera_de_recorrido`, `descarga_pedida`, `descarga_enlace`, `detalle_llamadas_descargado` y los dos de R102.3 |
| Técnicos | `llamada_timbrando`, `grabacion`, `grabacion_subida`, `estado_participante`, `audio_conectado`, `audio_desconectado`, `prueba_audio`, `pacer_ajuste`, `prueba_discado`, `prueba_discado_resultado`, `descarga_reintentada`, `descarga_lista`, `descarga_fallida`, `usuario_desactivado`, `usuario_reactivado` |

Criterios de aceptación:

- [ ] Un test falla si un tipo del CHECK de `invoke.evento` no tiene traducción ni grupo. Así los tipos que agreguen pedidos futuros (por ejemplo los de C100) entran clasificados.
- [ ] Un tipo sin traducción, si llegara a pasar, se muestra con su nombre técnico y como técnico; nunca se pierde.

### R102.3 La auditoría también queda registrada

Dos tipos de evento nuevos, en una migración nueva (regla 4):

- `auditoria_consultada`: quién, qué estudio y qué teléfono (normalizado), y cuántos casos encontró (C102).
- `auditoria_descargada`: quién, qué estudio, de caso o de estudio, los filtros y cuántas filas.

Criterios de aceptación:

- [ ] Cada búsqueda de C102 deja `auditoria_consultada`; cada descarga de C102 o C103, `auditoria_descargada`.
- [ ] Los dos aparecen en la auditoría de estudio (C103) como operativos.

### R102.4 Formato y acceso

- CSV en UTF-8 con BOM y punto y coma, como C32, para que Excel en castellano lo abra bien. El nombre del archivo dice estudio, tipo y rango, por ejemplo `BCO24_auditoria_caso_099123456.csv` y `BCO24_auditoria_estudio_2026-12-01_a_2026-12-28.csv`.
- Acceden supervisión y administración, a todos los estudios, como hoy. La base lo vuelve a mirar con una función del estilo de `puede_descargar_detalle` (regla 3). Investigación no accede.

## C102 Auditoría de caso

En la sección del supervisor se agrega «Auditoría de caso». El supervisor elige el estudio en un selector, escribe un teléfono y ve la historia de cada caso que tiene ese número.

### R102.5 Búsqueda

- El número se normaliza con `invoke.normalizar_telefono`, como la muestra (`telefono.numero_normalizado`).
- Se buscan los casos del estudio que tienen ese teléfono en la muestra (índice `telefono_estudio_numero_idx`) y también los que tienen una llamada a ese número (el número de `llamada_originada`).
- Si hay más de un caso, se listan con identificador, muestra, estado y última disposición, y el supervisor elige; con uno solo, se abre directo.

Criterios de aceptación:

- [ ] «099 123 456», «099123456» y «+598 99 123 456» encuentran el mismo caso.
- [ ] Un número que no está en la muestra pero se llamó desde un caso encuentra ese caso.
- [ ] Un número sin casos en el estudio dice «Ese número no tiene casos ni llamadas en este estudio».
- [ ] La búsqueda responde en menos de 3 segundos en un estudio de 50.000 casos. Si hace falta un índice nuevo (por ejemplo sobre el número de las llamadas), va en la migración.

### R102.6 Línea de tiempo del caso

Todos los eventos del caso, del más viejo al más nuevo, con las columnas de R102.1:

- desde `caso_creado` y la carga de la muestra hasta hoy, sin límite de cantidad;
- las llamadas a todos sus teléfonos, con las del número buscado resaltadas y un filtro «Solo este número»;
- operativos por defecto y una casilla «Incluir técnicos» (R102.2);
- las pantallas de la entrevista con su hora y su tiempo, sin las respuestas;
- las correcciones de clasificación (C60), las notas (C31), las reservas y agendas, los cierres con su motivo y el suplente activado, si lo hay.

Criterios de aceptación:

- [ ] Ejemplo: un caso de preview con dos intentos muestra, en orden, «Seleccionado del estudio y asignado a Ana Pérez», «Llamada al 099123456», «Disposición de teléfono: 6 No contesta», «Liberado», y lo mismo para el segundo intento, cada uno con fecha y hora con segundos.
- [ ] Ejemplo: un caso de predictivo muestra «Seleccionado del estudio por el discador predictivo» antes de «Conectado con Ana Pérez».
- [ ] Un caso con 300 eventos se muestra completo.
- [ ] Con el filtro «Solo este número» quedan solo los eventos de llamadas a ese número.

### R102.7 Descarga del caso

- [ ] El botón «Descargar» baja lo que se está viendo (respeta los filtros) en el formato de R102.4, directo, sin cola.
- [ ] Si el número está en varios casos, se puede bajar uno o todos en el mismo archivo, con la columna caso.
- [ ] Cada descarga deja `auditoria_descargada` (R102.3).

## C103 Auditoría de estudio

En la sección del supervisor se agrega «Auditoría de estudio»: el registro de todos los eventos de un estudio, con filtros, una vista previa y descarga. No es una pantalla con todo, porque un estudio grande tiene cientos de miles de eventos.

### R103.1 Filtros y vista previa

- **Filtros:** estudio (obligatorio), desde y hasta (por defecto, los últimos 7 días), encuestador (uno, varios o todos), tipo de evento (por grupo y por tipo) y la casilla «Incluir técnicos» (apagada por defecto).
- **Vista previa:** el total de eventos que coinciden y las primeras 50 filas, con las columnas de R102.1. Desde una fila se abre la auditoría de ese caso (C102).

Criterios de aceptación:

- [ ] Incluye los eventos con `estudio_id` del estudio, tengan o no caso: asignaciones, llamadas, sesiones e inactividad de sus encuestadores, cambios de configuración, cargas de muestra, descargas y auditorías.
- [ ] Ejemplo: filtro encuestador «Ana Pérez», últimos 7 días, solo «Asignaciones» y «Disposiciones»: lista qué casos tomó Ana y cómo los clasificó, con fecha y hora.
- [ ] El total y la vista previa aparecen en menos de 5 segundos para un estudio de 1 millón de eventos.

### R103.2 Descarga

Mismo patrón que C32 (`detalle_llamadas.py`):

- Hasta 50.000 eventos, la descarga es directa.
- Más que eso, va por la cola de C20: se suma el tipo `auditoria` a `invoke.descarga` (hoy admite `grabaciones`, `detalle_llamadas` y `fuera_de_recorrido`). El trabajo `descargas` arma el CSV en el bucket y la pantalla da el enlace de 24 horas, con sus eventos `descarga_pedida` y `descarga_enlace`.

Criterios de aceptación:

- [ ] El archivo trae exactamente los eventos de la vista previa, con las columnas de R102.1, en orden de fecha y hora.
- [ ] Un pedido de 500.000 eventos se arma en segundo plano sin frenar la sala ni el discador.
- [ ] Solo quien pidió la descarga puede usar el enlace, como hoy en `enlace_descarga`.
- [ ] Cada descarga, directa o por cola, deja `auditoria_descargada` (R102.3).

## P1, P2 y decisiones tomadas

**P1, si entra en la misma entrega**

- Desde la ficha del caso (`/api/casos/{id}`), un enlace «Ver auditoría» que abre C102 con ese caso.
- En C103, guardar un juego de filtros con nombre (por ejemplo, «Asignaciones y disposiciones de la semana»).

**P2, fuera de esta entrega**

- Excel además de CSV.
- Auditoría de varios estudios a la vez, para administración.

**Decisiones tomadas.** El documento no tiene preguntas abiertas: todas se definieron con Equipos antes de cerrarlo.

| Tema | Decisión |
| --- | --- |
| Cómo se busca un caso | Se elige el estudio y se escribe el teléfono |
| Qué muestra la auditoría de caso | Todo el caso, con las llamadas al número buscado resaltadas y un filtro «Solo este número» |
| «Seleccionado del estudio» | Se deduce de `caso_asignado` (preview, power, manual, sala) y de la `llamada_originada` del pacer (predictivo); no se crea un evento nuevo |
| Eventos de la auditoría de estudio | Operativos por defecto; los técnicos se suman con una casilla |
| Respuestas del cuestionario | No se muestran: solo qué pantallas, cuándo y cuánto tiempo |
| Acceso | Supervisión y administración, a todos los estudios, como hoy; investigación no accede |
| Registro de uso | Cada consulta y cada descarga deja su evento |

## Costo, métricas y despliegue

**Costo: prácticamente cero.** Son consultas sobre la base que ya está pagada. Las cifras de Cloud Run Jobs salen de la [página de precios](https://cloud.google.com/run/pricing) (US$0,000018 por vCPU-segundo, US$0,000002 por GiB-segundo, mínimo 1 minuto, 240.000 vCPU-segundos gratis por mes); la de salida de datos es aproximada.

| Concepto | Supuesto | Costo aproximado |
| --- | --- | --- |
| Auditoría de caso | Consulta y descarga directa en la instancia existente | US$0 |
| Auditoría de estudio directa | Hasta 50.000 eventos, en la instancia existente | US$0 |
| Auditoría de estudio por cola | 500.000 eventos, unos 100 MB de CSV, 2 minutos del trabajo `descargas` | unos US$0,002 de cómputo, dentro del nivel gratuito |
| Salida del archivo | 100 MB descargados del bucket | del orden de US$0,01 |
| Índice nuevo, si hace falta (R102.5) | Espacio en Cloud SQL | despreciable |

**Métricas de éxito**

- Un reclamo por llamadas se responde con la auditoría de caso en menos de 1 minuto, sin pedir datos a sistemas.
- Búsqueda de C102 en menos de 3 segundos; vista previa de C103 en menos de 5 segundos (R102.5, R103.1).
- El 100 % de las consultas y descargas tiene su evento (R102.3).

**Despliegue**

- Una migración nueva a continuación de la última aplicada: los tipos `auditoria_consultada` y `auditoria_descargada`, el tipo `auditoria` en `invoke.descarga`, la función de acceso, y el índice si hace falta. Los GRANT nuevos van a `db/accesos_esperados.txt` (regla 5).
- Pruebas automáticas para cada criterio de aceptación, incluido el test de R102.2 que exige traducción y grupo para cada tipo.
- Claude Code entrega `docs/DESPLIEGUE - C102 y C103 auditoría de caso y de estudio.md` con los comandos completos: conexión a cada máquina, variables de entorno y en qué máquina corre cada bloque, numerados y en orden. La suma a `GUIAS` en `tests/test_despliegue_doc.py` y en `scripts/verificar_despliegues.py`, y la imagen nueva del trabajo `descargas` (regla 14).
- No corta llamadas.
