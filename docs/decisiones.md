# Registro de decisiones — INVOKE 2

Nov 20, 2026 · @Equipos · actualizado con el encargo de cierre de la Fase 1, la validación contra Asterisk y las dos tandas de correcciones del despliegue (Dec 4, 2026)

## Cómo leer este registro

Una decisión vale hasta que aparezca evidencia que la contradiga; si cambia, se registra acá con su motivo (PRD).

| Prefijo | Qué es |
| --- | --- |
| **ADR** | Decisiones de arquitectura: las 10 del PRD más ADR-011 a ADR-013, nacidas al implementar |
| **DI** | Decisiones de implementación: detalles que los documentos no fijaban y el código tuvo que resolver. Las marcadas *provisoria* esperan a investigación |
| **P** | Pendientes: lo que sigue abierto, quién lo resuelve y qué bloquea |

Las definiciones de disposiciones y fórmulas no están acá: viven en el `Diccionario de disposiciones` y en `Fórmulas de reporte y mapeo AAPOR`, que la implementación lee literalmente.

### Arquitectura

```mermaid
flowchart LR
  N[Navegador<br/>puesto, sala, admin, editor] -->|HTTPS| F[Firebase<br/>Hosting, Auth, Functions]
  N -->|WebSocket| CR[Cloud Run<br/>sala, ari, pacer]
  N -->|SIP/WSS, SRTP| T[coturn]
  T -->|audio relay| A[Asterisk 22]
  F -->|psycopg 3, VPC| PG[(Cloud SQL<br/>Postgres)]
  CR --> PG
  CR -->|ARI| A
  A -->|realtime PJSIP| PG
  A --> TR[Trunk SIP existente<br/>PSTN]
```

Postgres decide; Cloud Run reacciona. Ningún componente le pregunta a Asterisk ni a Firebase el estado de nada.

## Decisiones de arquitectura del PRD

### ADR-001 — Postgres es la fuente de verdad; Firebase no

**Estado:** implementada.

- **Decisión.** Muestra, cuotas, respuestas y reportes viven en Cloud SQL Postgres. Firebase autentica y, opcionalmente, pinta presencia.
- **Dónde.** `db/migrations/0003`–`0006`. La asignación usa `SELECT … FOR UPDATE SKIP LOCKED` en `invoke.asignar_caso`, más un índice único parcial sobre `caso_estado.asignado_a` (un participante, un caso). Los roles salen de `invoke.usuario`, no de custom claims.
- **Excepción.** El estado del encuestador vive en `invoke.participante_estado` y se espeja a Firestore `presencia/` solo con `INVOKE_ESPEJO_FIREBASE=1`.
- **Verificación.** `test_asignacion_concurrente_skip_locked`: dos conexiones reales compiten por un caso; una lo obtiene y la otra sigue sin esperar.

### ADR-002 — Log de eventos inmutable, sin contadores mutables

**Estado:** implementada.

- **Decisión.** Toda transición es una fila de `invoke.evento` (32 tipos). Ningún reporte lee contadores.
- **Dónde.** `0004_eventos.sql`. Un trigger rechaza UPDATE, DELETE y TRUNCATE aunque lo intente el dueño, y la aplicación solo tiene INSERT y SELECT. Respuestas y calidad de red son tablas de hechos con la misma protección. No existen `surveyCount` ni `completedCount`: el avance de cuotas y el "estudio completo" son vistas sobre completas.
- **Matiz.** El asignador necesita una proyección operativa, que no es un contador de reporte (ADR-012).
- **Verificación.** `test_evento_inmutable`, `test_accesos`.

### ADR-003 — Asterisk moderno con ARI, no AMI

**Estado:** implementada y validada contra Asterisk 20.6 y después contra Asterisk 22.5, la versión de producción, en el PBX de laboratorio (44 de 44, ver «Hallazgos»). Falta el trunk del proveedor y el audio de un navegador real (P-01).

- **Decisión.** Asterisk 20+ con `chan_pjsip`, WSS hacia el navegador, trunk existente hacia la PSTN y control por ARI.
- **Dónde.** `infra/asterisk/` (AMI deshabilitado en `modules.conf`). `services/ari/traductor.py` convierte eventos ARI en hechos. Cada llamada se origina con `channelId = llamada_id`, así que no hay correlación manual por `actionId`/`uniqueId` (las 956 líneas del `CallManagerImpl` legacy).
- **Regla de acoplamiento.** La aplicación nunca consulta a Asterisk el estado de una llamada. Al reiniciar, `services/ari` reconstruye qué canal es de qué puesto leyendo la base.
- **Verificación.** `tests/test_ari.py` con un puerto doble: preview, no contesta, abandono, máquina y canal ajeno. Contra Asterisk real, `scripts/probar_pbx.py` (`docs/despliegue.md`, apéndice A).

### ADR-004 — SIP.js con interfaz propia; teclado según el modo

**Estado:** implementada; el codec sigue abierto (P-02).

- **Decisión.** SIP.js embebido. El control de llamada va en la pantalla del cuestionario. El teclado es un panel que aparece solo en modo manual.
- **Dónde.** `web/js/telefono.js`; SIP.js 0.21.2 vendoreado como ESM en `web/vendor/sip.js`, sin build. En manual el sistema sí ve la llamada: pasa por Asterisk y su disposición se registra como en los otros modos, sin forzar "Contesta" como el `CatiControlManualMode` legacy.
- **Codec.** G.711 (`alaw,ulaw`) en todos los puestos y en el trunk: Asterisk solo puentea. Opus se habilita **por encuestador** (`invoke.participante.opus_habilitado`), y `credenciales.rotar_sip` escribe `ps_endpoints.allow` en cada inicio de sesión: `alaw,ulaw` por defecto, `opus,alaw,ulaw` para quien lo tenga. La consola muestra el códec que negoció cada puesto y cuántos están transcodificando. Hasta la migración 0009 el valor por defecto incluía Opus en todos los puestos (encargo de cierre, D1).

### ADR-005 — TURN propio desde el día uno

**Estado:** implementada.

- **Dónde.** `infra/coturn/turnserver.conf` con `use-auth-secret` y cuotas para 30 sesiones. Solo retransmite hacia el PBX: no es un proxy abierto. La API entrega credenciales efímeras (HMAC del secreto compartido) en `invoke/servicios/credenciales.py`.
- **Dónde corre.** En una VM propia, no en la del PBX: coturn solo retransmite hacia la IP pública del PBX, y en la misma VM ese tráfico tendría que salir y volver a entrar por la misma IP pública (*hairpin*), algo que GCE no garantiza. Una e2-small cuesta menos que averiguarlo en el piloto.
- **Monitoreo.** El puesto reporta en cada muestra de `getStats()` si el candidato elegido es `relay`. La consola lo muestra como "TURN" y la proporción se consulta sobre `invoke.calidad_red`.

### ADR-006 — Cuestionario como JSON con esquema, editado gráficamente

**Estado:** implementada.

- **Dónde.** `schemas/cuestionario.schema.json` (JSON Schema 2020-12). Cubre el piso del DTD legacy: simple y múltiple (con "otro" y opción exclusiva), grilla, texto con patrón, número, código, fecha, hora, fórmula, validaciones por tipo y de pantalla, saltos por opción y por regla, fin con disposición, aleatorización de bloques, opciones y filas, y sustitución `{ficha.x}` / `{VAR}` / `{VAR.texto}`. Editor gráfico en `web/editor.html`, con vista previa que corre el motor real.
- **Versiones.** Una versión publicada no se modifica (trigger). Cada respuesta guarda el cuestionario con el que se registró.
- **Sin PYR.** No hay conversor. Los códigos 1998 y −1, reservados en el legacy, el esquema los rechaza.

### ADR-007 — El participante de la llamada es una abstracción

**Estado:** implementada como frontera.

- **Dónde.** Tabla `invoke.participante` con `tipo` (`encuestador_webrtc`, `agente_ia`). El asignador, el pacer y las proyecciones hablan de participante. El protocolo está en `invoke/dominio/participante.py`. El motor de cuestionario corre sin interfaz (`Motor.recorrer`): un agente de IA consumiría el mismo JSON.
- **Costo.** Una frontera de interfaces; el agente de IA no se construye (Fase 4).

### ADR-008 — Toda llamada pertenece a un caso, y el caso declara su origen

**Estado:** implementada.

- **Dónde.** `invoke.caso.origen` (`marco`, `derivado`, `reemplazo_manual`, `lista_externa`), `caso_origen`, `usuario_creador` y `motivo`, con CHECKs que exigen los campos según el origen. `invoke.clasificar_numero` detecta el caso límite (el "derivado" ya estaba en la muestra). `invoke.crear_caso_fuera_de_marco` exige el flag del estudio y el tope de la guía, y hereda estrato y propiedades como valor inicial editable. El diálogo de tres opciones aparece antes de discar y no se puede saltear.
- **No hay huérfanas.** Una disposición de teléfono sin caso se rechaza en la base, salvo en una llamada originada como administrativa, que no cuenta como intento.
- **Verificación.** `test_fuera_de_marco`, `test_tope_fuera_de_marco_por_guia`, `test_llamada_huerfana_rechazada`.

### ADR-009 — Vista de compatibilidad CDR, con fecha de caducidad

**Estado:** implementada; equivalencias pendientes (P-04).

- **Dónde.** `invoke.cdr_compat` (`0008_cdr_compat.sql`) y `GET /api/cdr`. Tiene campaña, agente, las dos disposiciones en un campo separado por `|`, intentos por franja, estrato, tipo de marcador y la marca `es_estudio` (en lugar de la lista de nombres en el script). El rol `invoke_lectura` es para el script del tablero.
- **Sin equivalente.** Los códigos 30, 31 y 32 salen como `SIN_EQUIVALENTE:<código>`, nunca forzados a otro valor. Mientras la columna de equivalencias del diccionario siga vacía, sale la etiqueta propia de INVOKE 2.
- **Retiro.** Escrito en la cabecera de la migración: la vista y el tablero viejo se retiran juntos el día que no quede ningún estudio en la solución anterior.

### ADR-010 — El stack es el de `paneles`, con una desviación acotada

**Estado:** implementada.

- **Dónde.** Python 3; Cloud Functions con único punto de entrada y ruteo propio (`functions/main.py` → `invoke/enrutador.py`); Cloud SQL con psycopg 3; migraciones SQL numeradas; Firebase Auth; HTML, CSS y JS plano sobre Hosting; pytest; región `southamerica-east1`. Tres procesos en Cloud Run (`services/ari`, `sala`, `pacer`), que son la única desviación.
- **Convenciones.** Las invariantes viven en la base, hay un `CLAUDE.md` con reglas duras y `scripts/verificar_accesos.py` falla si una migración abre un acceso de más. Tipos del frontend con JSDoc y `tsc --checkJs` en CI, sin `dist/`.
- **Aviso.** El repositorio `paneles` no estuvo accesible durante la implementación. El stack se siguió según su descripción en el PRD (P-09).

## Decisiones de arquitectura nuevas

### ADR-011 — Una pata de audio permanente por puesto

- **Decisión.** Al empezar el turno el navegador hace una sola llamada SIP a `sala-<participante>`, que entra a Stasis y queda en un puente mixto propio (`puesto-<id>`). Cada respondente se suma a ese puente desde ARI; colgar corta la pata del respondente, no la del puesto.
- **Por qué.** El camino H del PRD tiene un presupuesto de menos de 1 s desde el "hola" hasta la pantalla lista. Con la pata permanente el audio ya está negociado (ICE, DTLS, TURN) cuando alguien atiende, y el traspaso es agregar un canal a un puente. La ficha viaja en el mismo aviso de la sala. Además, los cuatro modos de discado usan el mismo mecanismo.
- **Seguridad.** El dialplan solo acepta `sala-N` si el endpoint autenticado es `pN`. La credencial SIP es efímera y en la base solo queda el hash md5.
- **Costo.** Un canal por puesto conectado (30 en pico). Si el puesto pierde la red, la pata se cae y el navegador reconecta solo.

### ADR-012 — Proyección operativa del caso, escrita solo por el trigger de eventos

- **Decisión.** `invoke.caso_estado` guarda lo que el asignador necesita leer rápido: estado, próximo intento, agenda, intentos por franja, sustituto activo y si hubo abandono. La escribe exclusivamente el trigger de `invoke.evento`, en la misma transacción y con `SECURITY DEFINER`; la aplicación no tiene privilegio de escritura sobre ella.
- **Por qué no contradice ADR-002.** No es un contador de reporte: ningún reporte la lee. Además es reconstruible: `invoke.reconstruir_caso_estado(caso)` la rehace reproduciendo los eventos, y `test_proyeccion_reconstruible` verifica que coincide con la incremental.
- **Cierres por tope.** Cuando la proyección cierra un caso por tope de intentos, de disposición o de franjas, emite el hecho `caso_cerrado`, así el cierre también queda en el log (DI-02).

### ADR-013 — El PBX: Asterisk 22 LTS de Ubuntu 26.04, en Docker bajo systemd, configurado como código

**Estado:** implementada, validada con la prueba de laboratorio (53 de 53 en Asterisk 22.5.2, contra una base que exige TLS) y desplegada por primera vez el 3 de diciembre de 2026; las correcciones de ese despliegue están en DI-37 a DI-46. El procedimiento está en `docs/despliegue.md`, pasos 6 a 8.

- **Contexto.** El PRD decide *qué* (Asterisk 20 o superior con ARI, ADR-003) pero no *cómo se instala y opera*. El PBX es parte del alcance: lo despliega y lo opera Equipos, así que su configuración se versiona y se prueba como el resto.
- **Versión y origen.** Asterisk 22 LTS, del paquete de Ubuntu 26.04 LTS (`asterisk`, `asterisk-modules`, `asterisk-core-sounds-es`; 22.5.2 al momento de escribir esto). Trae todo lo que el sistema usa (`chan_pjsip`, `res_ari`, `res_stasis_snoop`, `app_amd`, `res_config_pgsql`), verificado módulo por módulo, e incluye `codec_opus_open_source`: Asterisk oficial no trae un Opus libre (el de Sangoma es un binario cerrado), y sin él no hay Opus por encuestador (H4).
- **Por qué 22 y no 20.** La primera versión de este ADR usaba Asterisk 20.6 de Ubuntu 24.04, porque era el paquete disponible y fue lo primero que se validó. Asterisk 20 ya está en su etapa de solo parches de seguridad, que termina en octubre de 2027: el piloto habría tenido que migrar el PBX con el sistema funcionando. Asterisk 22 tiene soporte completo hasta 2028 y de seguridad hasta 2029, y como todavía no hay nada en producción, cambiar ahora cuesta lo mínimo. La migración se validó con la misma prueba y dejó los hallazgos de la tabla de abajo; el código de `services/ari` no cambió.
- **No se compila.** El paquete es lo que se prueba, y compilar suma un proceso de construcción que mantener y el problema del Opus libre. **Costo:** el paquete está en *universe* (parches de la comunidad, no de Canonical) y va atrasado respecto de Asterisk oficial (22.5.2 contra 22.10). Se mitiga reconstruyendo la imagen todos los meses y ante cada aviso de seguridad (`docs/despliegue.md`, «Operar»).
- **Empaquetado.** Una imagen Docker propia (`infra/asterisk/Dockerfile`, base `ubuntu:26.04`) con las plantillas `.conf` del repositorio; `entrypoint.sh` las completa con variables de entorno al arrancar y crea lo que en un contenedor nadie crea (el directorio del socket de control y el de grabaciones). El contenedor usa la red del host (sin NAT de Docker sobre 10.000 puertos RTP) y lo gobierna una unidad de systemd (`invoke-pbx.service`) en una VM Ubuntu 26.04 LTS. No se usó Container-Optimized OS porque el host necesita `gcloud` (secretos), `certbot` y systemd.
- **Secretos.** `cargar_entorno.sh` los trae de Secret Manager a `/run` (tmpfs) en cada arranque, con una cuenta de servicio que solo lee esos tres secretos. No hay secretos en la imagen ni en el disco de la VM.
- **Superficie.** Solo `chan_pjsip` (en Asterisk 22 ya no existe `chan_sip`), AMI apagado, CDR y CEL apagados (el registro es `invoke.evento`, ADR-002), sin MWI, música en espera, ADSI ni STIR/SHAKEN, ARI en la IP privada, SIP 5060 solo desde el proveedor, WSS con certificado de Let's Encrypt y renovación que espera a que no haya canales. Lo que se carga está en `modules.conf` con el motivo de cada exclusión, y el arranque no deja errores ni advertencias en el log.
- **Conexión a la base.** Asterisk llega a Cloud SQL por el Cloud SQL Auth Proxy de su VM: en claro por loopback hasta el proxy, y con TLS y la identidad de la cuenta de servicio desde el proxy hasta la base, que exige cifrado (DI-38).
- **Endpoints.** Los de los puestos son realtime desde Postgres, con un usuario de solo lectura, porque la API rota la credencial en cada sesión (DI-12) y Asterisk no tiene que recargar nada. El trunk y los transportes van en archivo: no cambian en operación.
- **NAT.** GCE hace NAT 1:1, así que el PBX declara su IP pública (`external_media_address` y `external_signaling_address` hacia afuera de `10.0.0.0/8`) y publica como candidato ICE de host la IP pública mapeada (`rtp.conf`). No hace falta STUN en el PBX (se quitó `STUN_HOST`).
- **Prueba.** Hay un dialplan de laboratorio (`laboratorio/extensions_laboratorio.conf`) que simula la PSTN con canales Local: persona, ocupado, no contesta, contestador e inexistente. Con él, `scripts/probar_pbx.py` recorre los flujos de ARI contra la misma imagen. Se activa solo con `INVOKE_PBX_LABORATORIO=1`, nunca en producción. La base del laboratorio exige TLS y Asterisk entra por un proxy local, como en producción (DI-38). Se corre antes de cada cambio en `infra/asterisk` o en `services/ari`, y después de cada reconstrucción de la imagen. Lo que corre en la VM y no en el contenedor (`cargar_entorno.sh`) tiene su propia prueba (DI-37).
- **Alternativas descartadas.** Quedarse en Asterisk 20: obliga a migrar en pleno piloto. Compilar Asterisk 22 oficial: parches más rápidos, pero un proceso de construcción que mantener y sin Opus libre; queda como salida si un aviso de seguridad no llega al paquete. Asterisk instalado directo en la VM sin contenedor: la configuración quedaría fuera del ciclo de versiones del repositorio. Un PBX administrado de terceros: contradice ADR-003 (control por ARI) y el costo de licencia que motiva el proyecto.

## Decisiones de implementación

Lo que los documentos dejaron sin precisar y el código resolvió. Las provisorias se cambian por configuración o con una migración nueva, sin tocar lógica.

| # | Decisión | Dónde | Estado |
| --- | --- | --- | --- |
| DI-01 | Los reportes se calculan con un **instante de corte** (`p_hasta`): el mismo pedido da el mismo número aunque el estudio siga corriendo. Por defecto, el reloj del momento. | `invoke.clasificar_casos`, `conteo_tasas` | Tomada |
| DI-02 | El cierre por tope queda como evento `caso_cerrado`, para que el corte en el tiempo sepa cuándo un no-contacto pasó a definitivo. | `invoke.cerrar_caso` | Tomada |
| DI-03 | Casos sin resolver: en un reporte **parcial** quedan "en proceso" (EP) y fuera de las tasas. En el de **cierre**: nunca llamado o sin contacto → UD; agendada sin cierre o contactado sin disposición → NC; con abandono → AB. | `0007_reportes.sql` | Tomada |
| DI-04 | Un caso con un abandono (30) o un falso positivo de AMD (32) y sin disposición de encuesta posterior se clasifica AB. | `clasificar_casos` | Tomada |
| DI-05 | Abandonada: espera de 24 h, en franja rotada, tope 2. Nunca vuelve al pacer: el asignador la ofrece en **preview** aunque el estudio esté en power o predictivo (regla del diccionario). | `regla_reintento_defecto`, `asignar_caso` | Provisoria |
| DI-06 | Topes por defecto: 8 intentos por caso y 3 por franja; ninguna disposición tiene tope propio salvo la abandonada. Franjas por defecto de la línea base: mañana 09:00–16:30 y tarde 16:30–21:00 (hora de Montevideo). | `invoke.estudio`, trigger de defectos | Provisoria |
| DI-07 | La disposición 50 "No aplica" no está en los grupos del documento de fórmulas: provisoriamente es **NE**. | `disposicion_encuesta` | Provisoria |
| DI-08 | Estados extendidos 13–18: sin símbolo de cálculo. Las finales se reportan aparte como "SC", y Recall, Retomar y Corregir (15, 16, 18) reabren el caso. Solo los aplica un supervisor. | `disposicion_encuesta.efecto_caso` | Tomada |
| DI-09 | Cascada del asignador heredada del `FIFOScheduler`: agenda propia en ventana estrecha (±30 min) → agenda libre estrecha → agenda propia → agenda libre → pool común. En el pool, cada pedido sortea primero la población (frescos o reintentos, DI-24) y dentro de ella elige por prioridad de guía y **orden aleatorio reproducible** (DI-25), en lugar del `rand()` por consulta del legacy. La agenda es una ventana única, no la ventana diaria repetida (ambigua en el legacy). | `invoke.asignar_caso`, `invoke.pedir_al_pool` | Tomada |
| DI-10 | Cuotas: tres tipos como el legacy (pregunta, área, propiedad de la ficha), con objetivo absoluto o % del objetivo del estudio. Las de área y propiedad filtran la asignación. Las de pregunta se evalúan **en cada pantalla**, no como foto al cargar el caso. Una completa que excede la cuota por concurrencia se acepta: no se descarta una entrevista hecha. | `cuota_avance`, `evaluar_cuotas` | Tomada |
| DI-11 | Teléfonos normalizados al número nacional significativo uruguayo (sin 598 ni 0). Hace que la lista negra sea transversal de verdad: `099 123 456` y `+598 99 123 456` son el mismo número. | `invoke.normalizar_telefono` | Tomada |
| DI-12 | Credenciales SIP efímeras: se rotan en cada inicio de sesión y en la base solo queda `md5(usuario:realm:clave)`, sin el texto plano que tenía el legacy. TURN con credenciales REST de 12 h. | `credenciales.py`, `asterisk.ps_auths` | Tomada |
| DI-13 | El servidor no confía en el navegador: antes de aceptar una completa, recorre la entrevista entera con el motor Python. Si hay errores, o el flujo termina con otra disposición, la completa se rechaza. | `estacion._validar_completa` | Tomada |
| DI-14 | Aleatorización reproducible: la semilla es el id del caso (FNV-1a + mulberry32, idénticos en Python y JS). Retomar una entrevista muestra el mismo orden. | `cuestionario.py`, `motor.js` | Tomada |
| DI-15 | Comandos de telefonía por una cola en Postgres (`comando_telefonia`, LISTEN/NOTIFY + SKIP LOCKED) con un único consumidor ARI. La API y el pacer nunca hablan con Asterisk. | `services/ari/main.py` | Tomada |
| DI-16 | La sala se alimenta de `pg_notify` del trigger de eventos. Hay como mucho una foto por segundo por estudio para la consola, y la ficha del caso viaja dentro del aviso de conexión. | `services/sala/main.py` | Tomada |
| DI-17 | "Llamada descartada": el pacer corta llamadas que todavía timbran porque la sala se vació. No es intento ni abandono, y el caso vuelve tal cual. | `services/pacer`, trigger | Tomada |
| DI-18 | Power: N = 1 / tasa de contacto observada en la franja (últimos 14 días, mínimo 30 intentos; si no, N inicial), acotado por N máximo. Predictivo: baja R 25 % si el abandono real supera el objetivo y sube 0,05 si hay ocio de más de 15 s. Actúa solo con 20 o más conexiones en la ventana y registra como mucho un ajuste por minuto. | `invoke/dominio/pacer.py` | A calibrar |
| DI-19 | La tasa de contacto se implementó literal: Agendada y Fuera de Cuota entran como NC en el denominador pero no en el numerador, aunque hubo contacto. **A revisar con investigación**: probablemente deberían contarse como contacto. | `formulas.tasas_marco` | A revisar |
| DI-20 | Exportación: una variable 0/1 por opción en las múltiples y una por fila en las grillas. Cada registro lleva `origen` y `ponderable` (0 para fuera de marco), y el .sav lleva etiquetas de variable y de valor. | `exportacion.py` | Tomada |
| DI-21 | El supervisor escucha con `snoop` de ARI sobre la pata del encuestador (oye a las dos partes). Con "susurrar" le habla solo al encuestador. Para escuchar, conecta su propia pata de audio desde la consola. | `supervision.escuchar` | Tomada |
| DI-22 | La lista externa se carga como guía con `origen = lista_externa`: queda fuera del marco (decisión 8 del diccionario) y lleva quién la cargó. | `muestra.cargar_guia` | Tomada |
| DI-23 | Un estudio fija sus versiones de diccionario y fórmulas al activarse: un trigger impide cambiarlas después. | `tg_estudio_versiones_fijas` | Tomada |
| DI-24 | **Mezcla de frescos y reintentos** (encargo H1). `estudio.proporcion_frescos` (0,5 por defecto) es la probabilidad de sortear la población de casos nunca intentados en **cada pedido** al pool, del asignador y del pacer; no es un cupo acumulado. Fresco = `caso_estado.intentos = 0`, que el trigger deriva del log. Si la población sorteada está vacía se usa la otra: nadie espera porque "su mitad" se agotó. Cada entrega registra la población en el evento (`poblacion`, `sorteo`) y la consola muestra el reparto efectivo del día junto al configurado. | `invoke.pedir_al_pool`, `invoke.reparto_frescos` | Tomada |
| DI-25 | **Orden aleatorio reproducible** (encargo H3). Cada guía tiene una `semilla` fijada al cargarla y registrada en `muestra_cargada`; el orden de cada caso es `orden_determinista(semilla, número de línea)`, un hash MD5 (los casos creados desde el puesto usan su id). La misma guía con la misma semilla da el mismo orden. El orden no se modifica después (trigger). El pool lee el índice `caso_pool_idx (estudio_id, guia_id, orden_aleatorio)` guía por guía: el plan es `Index Scan using caso_pool_idx` + `LockRows`, sin `Sort` (verificado con `EXPLAIN` sobre 20.000 casos, `test_el_pool_lee_el_indice`). | `0010_orden_y_frescos.sql` | Tomada |
| DI-26 | **Se graban todas las llamadas de encuesta conectadas** (encargo H2); reemplaza al muestreo por estudio. `llamada_originada.grabar` es siempre verdadero para encuesta y falso para administrativas; `estudio.muestreo_grabacion` queda sin uso. `services/ari` baja cada grabación por ARI, la sube al bucket (`<estudio>/<AAAA>/<MM>/<DD>/<llamada>.wav`) con verificación de MD5, registra `grabacion_subida` y recién entonces la borra del PBX. Si el proceso se reinicia retoma desde `invoke.grabacion_pendiente`. La consola escucha con una URL firmada de 15 minutos. Las completas de origen fuera de marco ya no "entran con prioridad al muestreo": quedan marcadas para **revisión prioritaria** de su grabación. | `services/ari/grabaciones.py`, `invoke/servicios/grabaciones.py` | Tomada |
| DI-27 | El traductor de ARI deriva el estado de una llamada que termina (atendida, conectada, AMD, abandono) de `invoke.llamada`, no de la memoria: un reinicio con llamadas en curso ya no escribe un no-contacto sobre una llamada conversada (encargo D2). La llamada se registra al originarla, así el estado «timbrando» llega a la sala (D3). | `services/ari/traductor.py` | Tomada |
| DI-28 | Las rutas del puesto que leen respuestas, inician la encuesta, evalúan cuotas o clasifican exigen que el caso sea del encuestador, o que la llamada clasificada sea suya (encargo D4). | `estacion._exigir_caso_propio` | Tomada |
| DI-29 | Los reportes (clasificación de casos, productividad, abandono, contacto observado) leen el diccionario de la versión del estudio: `estado`, `simbolo` y `efecto_caso`, sin códigos literales (encargo D5). Quedan dos literales con su test: `UD` para el caso nunca resuelto al cierre (definición del documento de fórmulas) y 31 en el conteo de contestadores detectados, porque el catálogo no tiene un atributo que lo distinga del 9. Siguen con literales, también testeados, dos invariantes de la base: "solo 4 habilita encuesta" y la marca de abandonada previa (30). | `0011_reportes_leen_diccionario.sql` | Tomada |
| DI-30 | Robustez: las expresiones del cuestionario tienen un límite de profundidad (64) además del de nodos, gemelo en Python y JS, y una definición anidada de más da 422 con mensaje (M1). La API convierte toda excepción en una respuesta JSON (500, o 503 si el pool de conexiones se agotó) (M2). El pool tiene tamaño y espera explícitos (`INVOKE_DB_POOL`, `INVOKE_DB_ESPERA_S`) y la concurrencia de Functions coincide con él (M3). La sala recalcula solo la foto de los estudios que cambiaron (M4). | `expresiones.py`/`.js`, `api.py`, `db.py`, `services/sala` | Tomada |
| DI-31 | **El AMD entra por ARI, no por el dialplan.** Toda llamada se origina hacia la aplicación Stasis (`amd,<llamada>` o `cliente,<llamada>`). En la de power y predictivo, `ari` registra la atención y le pasa el canal al dialplan con `continue` (`invoke-amd`), que corre `AMD()` y vuelve a Stasis con el resultado (`cliente,<llamada>,<AMDSTATUS>`). Originar directo al dialplan perdía los eventos de la atención (verificado contra Asterisk 20.6 y 22.5). | `services/ari/main.py`, `traductor.py`, `extensions.conf` | Tomada |
| DI-32 | El resultado `NOTSURE` del AMD se trata como persona: es preferible un encuestador que oye un contestador (y lo clasifica como 32, falso positivo) a cortarle a una persona. | `traductor.py` | Tomada |
| DI-33 | En un abandono, el mensaje de disculpas se reproduce entero y recién al terminar (`PlaybackFinished`) se corta. Antes se cortaba al empezar y la persona no oía nada. Si el mensaje no se puede reproducir, se corta igual. En producción el PBX no arranca sin el archivo. | `traductor.py`, `entrypoint.sh` | Tomada |
| DI-34 | Un encuestador con un caso sin clasificar no puede tomar casos de otro estudio ni iniciar sesión en otro estudio hasta clasificarlo. Antes, el caso pendiente "cruzaba" de estudio. | `0012_caso_pendiente_de_otro_estudio.sql`, `estacion.iniciar_sesion` | Tomada |
| DI-35 | `ari` solo trata como llamada a los canales cuyo id es un UUID (los que origina con `channelId = llamada_id`). Los demás canales (patas de puesto, snoop, Local del laboratorio) nunca generan hechos de llamada. | `services/ari/main.py` (`es_llamada`) | Tomada |
| DI-36 | Las plantillas se completan con una lista explícita de variables: sin ella, `envsubst` vaciaba las variables del dialplan (`${EXTEN:5}`, `${CHANNEL(endpoint)}`, `${LLAMADA}`) y el PBX arrancaba roto sin avisar. El contenedor no arranca si falta una variable o el certificado. | `entrypoint.sh` | Tomada |
| DI-37 | `cargar_entorno.sh` no termina en una lista `&&`: en producción la condición del laboratorio es falsa, la lista devuelve 1, el script sale con 1 y systemd nunca llegaba al `docker run` (C1 del primer despliegue). Se usa `if`, no un `exit 0` al final, que dejaría la trampa para la próxima línea. Los secretos se leen a variables antes de escribir el archivo: un `$(…)` dentro de un `echo` escondía la falla de `gcloud` y dejaba la clave vacía. `tests/test_infra_pbx.py` corre el script en los dos modos con `gcloud` simulado y verifica el código de salida. | `infra/asterisk/cargar_entorno.sh`, `tests/test_infra_pbx.py` | Tomada |
| DI-38 | **Asterisk llega a la base por el Cloud SQL Auth Proxy, no directo** (C2 del primer despliegue). Con la base en `ENCRYPTED_ONLY`, `res_config_pgsql` no completa el TLS desde el proceso de Asterisk: el handshake muere del lado del cliente (`could not accept SSL connection: EOF detected`) y el reintento en claro se rechaza (`no encryption`). La misma cadena desde `psql` en la misma VM conecta. Se reprodujo idéntico en el laboratorio con una base que exige TLS. La causa probable es un choque de inicialización de OpenSSL dentro del proceso; no hace falta confirmarla, porque la solución la esquiva: Asterisk se conecta en claro a `127.0.0.1:5432` (fijo en `res_pgsql.conf`, con `PGSSLMODE=disable`) y el proxy pone el TLS hacia la IP privada, autenticado con la cuenta de servicio (`roles/cloudsql.client`, un permiso de IAM y no de Postgres: no va en `db/accesos_esperados.txt`). El proxy corre como servicio de systemd (`invoke-sqlproxy`, binario con versión y hash fijos, avisa cuando escucha) y `invoke-pbx` lo exige (`Requires=` y `After=`): sin proxy no hay PBX, y el log dice por qué. Si el proxy se cae solo, systemd lo reinicia y Asterisk reconecta en la consulta siguiente (verificado en el laboratorio). **Descartado:** dejar la base en `ALLOW_UNENCRYPTED_AND_ENCRYPTED`. Funciona y la base solo tiene IP privada, pero por esa conexión viajan las credenciales SIP de todos los puestos, y como solución definitiva es una regresión que nadie recuerda a los seis meses. Para diagnosticar: el log de Asterisk no dice por qué falla una conexión a Postgres (P-16); el motivo está en el log del proxy y en el de Cloud SQL. | `infra/asterisk/invoke-sqlproxy.service`, `instalar_sqlproxy.sh`, `invoke-pbx.service`, `res_pgsql.conf`, `cargar_entorno.sh`, `scripts/proxy_tls_laboratorio.py`, `docs/despliegue.md` (4, 5.2 y 8.4) | Tomada |
| DI-39 | **Los comandos de `docs/despliegue.md` se pegan tal cual en bash y en zsh** (C3 y C4 del primer despliegue). Los valores que hay que escribir a mano son PALABRAS_EN_MAYÚSCULAS, nunca `<…>`, que el shell lee como redirección; donde se puede, el valor sale del archivo de valores o de `/etc/invoke/pbx.conf` y no se escribe. No se usa `read -p`, que en zsh lee de un coproceso. En zsh hace falta `setopt interactivecomments`: sin eso, zsh interactivo no reconoce los `#` y un comentario al final de una línea le llega al comando como argumentos (encontrado al probar C3). `tests/test_despliegue_doc.py` pasa cada bloque `bash` por `bash -n` y `zsh -n` y rechaza marcadores `<…>` y `read -p`. | `docs/despliegue.md`, `tests/test_despliegue_doc.py`, `.github/workflows/ci.yml` | Tomada |
| DI-40 | **El paso 12.3 es un script, no un bloque para pegar** (C5 de la segunda tanda). Un bloque pegado en una terminal no se corta cuando falla una línea: en el despliegue real faltó `python3.12`, `$PROYECTO` quedó vacío, el `.firebaserc` se escribió con `""` y `firebase deploy`, sin `--project`, eligió el proyecto activo de otro trabajo (`draga-inn`); se abortó a mano al ver el nombre. `scripts/desplegar_web.sh` corre con `set -euo pipefail`, verifica todo antes de escribir nada (`${PROYECTO:?}`, proyecto activo de `gcloud` igual a `$PROYECTO`, `python3.12`, `functions/.env.$PROYECTO` sin `INVOKE_AUTH_DEV`, `web/js/config.js` completo y del mismo proyecto), imprime `Desplegando a: <proyecto>` en una línea propia, pregunta si es ese cuando hay terminal, y pasa `--project "$PROYECTO"` a todo `firebase`. `tests/test_desplegar_web.py` lo corre con `gcloud`, `firebase` y `python3.12` simulados y con un `PATH` cerrado, y revisa que ningún comando `firebase` de las guías dependa del proyecto activo. | `scripts/desplegar_web.sh`, `docs/despliegue.md` (0.2, 12.3, Actualizar) | Tomada |
| DI-41 | **`web/js/config.js` no está en el repositorio** (C6). El versionado es `web/js/config.ejemplo.js`, con valores de ejemplo; cada entorno lo copia y lo completa (12.1), y la copia está en `.gitignore`. Hosting excluye el de ejemplo y sube el propio. El servidor local sirve el de ejemplo si falta el propio, para que la web arranque y avise. No es un tema de seguridad (la configuración de Firebase viaja al navegador): es que el repositorio deje de traer la configuración de un entorno pegada. Los valores de producción que se versionaron en `bfde4cd` siguen en la historia. | `web/js/config.ejemplo.js`, `.gitignore`, `firebase.json`, `scripts/servidor_local.py` | Tomada |
| DI-42 | **La clave inicial de un usuario tiene al menos 12 caracteres** (C7). Firebase Auth exige 6, y su `ValueError` llegaba a la pantalla como «error interno». `usuarios.CLAVE_MINIMA` es el único lugar donde está el número: la API lo valida antes de llamar a Firebase, con un 400 que lo nombra, y la web lo lee de `GET /api/usuarios/requisitos` para el `minlength` y el mensaje del formulario. Se pide más que Firebase porque esa clave la usa una persona real para entrar. Editar un usuario no pide clave, y si el correo ya existe en Firebase la clave se ignora. | `invoke/servicios/usuarios.py`, `invoke/api.py`, `web/js/admin.js` | Tomada |
| DI-43 | **El dialplan acepta puestos de cualquier largo** (C8). En Asterisk `X` es un dígito y `.` uno o más caracteres: `_sala-X.` exigía dos o más después de `sala-` y rechazaba a los puestos 1 a 9, que son todos los de un despliegue nuevo. El patrón es `_sala-.`; el control lo sigue haciendo la línea siguiente (`CHANNEL(endpoint)` igual a `p` más el número, si no `Hangup(21)`). `[invoke-entrante]` cubre también `s`, un dígito y `+E.164`. `tests/test_dialplan.py` aplica las reglas de patrones de Asterisk al `extensions.conf` real (falla con el patrón viejo), y el laboratorio mira el dialplan cargado, el rechazo en el log y que la encuestadora sea el puesto 1. Lo que el laboratorio no puede recorrer es la aceptación con un endpoint PJSIP real: su pata es un canal Local, que no tiene `CHANNEL(endpoint)`; eso lo cubre el paso 14. | `infra/asterisk/extensions.conf`, `tests/test_dialplan.py`, `scripts/probar_pbx.py` | Tomada |
| DI-44 | **Se disca el número normalizado, y un teléfono no discable no entra a la muestra** (C9, migración `0013`). `llamada_originada` lleva `numero_normalizado` además de `numero`, en el pacer (`reservar_casos_pacer`) y en la llamada manual; `ari` disca ese campo y se niega a discar un comando que no lo trae. El prefijo lo pone la plantilla: `INVOKE_TRUNK=PJSIP/+598{numero}@trunk`, porque Twilio exige E.164 con el signo. Discable es lo que dice `invoke.telefono_discable`: ocho dígitos que empiezan con 2, 4 o 9, el plan de numeración uruguayo. `invoke.telefono` lo exige con un `CHECK ... NOT VALID` (los teléfonos viejos no se revalidan, y `telefono_a_discar` los saltea); `muestra.cargar_guia` informa por línea los teléfonos que no cumplen, rechaza la línea si no le queda ninguno, y deduplica por número normalizado (antes, `099 123 456` y `099123456` en la misma línea rechazaban la línea entera por la clave única). El puesto lo dice antes de abrir el diálogo de tres opciones (`clasificar_numero` → `no_discable`). La normalización sigue en la base (regla 3): Python solo llama a las funciones. | `0013`, `services/ari/main.py`, `services/pacer/main.py`, `invoke/servicios/estacion.py`, `invoke/servicios/muestra.py`, `tests/test_discado.py` | Tomada |
| DI-45 | **`asterisk.ps_aors` tiene la columna `contact`** (C10, migración `0014`). Al enumerar contactos (`pjsip show contacts`, qualify) Asterisk 22 busca los AOR de contacto estático con `WHERE contact != '' ORDER BY contact`; sin la columna, la consulta entera falla con un ERROR. Medido en el laboratorio con `log_statement = all` en el rol de realtime: después de recargas, `pjsip show` y registros, las únicas columnas que aparecen en un WHERE u ORDER BY son `id` (las tres tablas) y `contact` (`ps_aors`). La columna queda vacía: los puestos registran dinámicamente y el trunk tiene su contacto en `pjsip.conf`. Los GRANT de tabla de la `0005` la alcanzan. El laboratorio verifica que una recarga y `pjsip show` de aors, contacts, endpoints y auths no dejen ERROR en el `messages.log` del PBX. | `0014`, `scripts/probar_pbx.py` | Tomada |
| DI-46 | **`ari` reusa el puente `puesto-<id>` si ya existe.** Crearlo con `POST /bridges/puesto-<id>` da 409 cuando Asterisk ya lo tiene, que es lo que pasa siempre que `ari` se reinicia (un despliegue, Cloud Run reciclando la instancia) y el puesto vuelve a conectar su pata: el traductor fallaba, no se emitía `audio_conectado` y el encuestador veía «el audio del puesto no está conectado» hasta reiniciar Asterisk. Lo encontró el laboratorio al correr C8 contra una base nueva, con los mismos ids de una corrida anterior; antes los ids siempre crecían. `test_puente_del_puesto_se_reusa_si_ya_existe`. | `services/ari/main.py` (`puente_de`) | Tomada |
| DI-47 | **La infraestructura se apaga y se prende con `scripts/infra.sh`** (`apagar`, `prender`, `estado`), para no pagar unos 300 USD por mes de piso (lo medido: 10 USD por día; `docs/costos.md`) mientras solo hay pruebas. Apagar no borra nada: Cloud Run queda sin instancias mínimas, las VM y Cloud SQL detenidas; el conector de VPC, los discos y las IP fijas siguen (unos 40 USD por mes). El orden es parte de la decisión: al apagar, `pacer` primero y `ari` al final, porque un comando de `invoke.comando_telefonia` no vence y `ari` lo discaría al prender; y nunca con llamadas por el trunk (se le pregunta al PBX, y si no se puede preguntar tampoco se apaga). Al prender, la base primero. `tests/test_infra.py`, con `gcloud` simulado. | `scripts/infra.sh`, `docs/apagar-y-prender.md`, `docs/costos.md` | Tomada |
| DI-48 | **El tablero lee un rollup diario por estudio y franja que es una proyección** (`invoke.tablero_dia`, migración `0015`). Lo escribe solo `invoke.tablero_actualizar` (dueño, `SECURITY DEFINER`); `invoke.reconstruir_tablero` lo rehace desde el log y solo la puede llamar el dueño; `verificar_accesos` lo trata como proyección. Ningún reporte oficial lo lee: ficha técnica, productividad y exportación siguen sobre `invoke.evento`. Cada cuenta replica la función que ya la muestra (`tasa_abandono`, `tasa_contacto_observada`, `reparto_frescos`, `clasificar_casos`, descartadas de la consola), y los tests lo comparan número por número. | `0015`, `invoke/servicios/tablero.py` | Tomada |
| DI-49 | **Atribución en el rollup.** Lo que es de la llamada (conectada, abandonada, falso positivo, intento, contacto) va al día y la franja en que se **originó**, como hacen `tasa_abandono` y `tasa_contacto_observada`; lo demás (descartadas, frescos, reintentos), a la hora de su evento. Lo que cae fuera de toda franja va a `fuera_de_franja`. «Completas» es el **cambio neto** del día en la cantidad de casos cuya última disposición de encuesta es C: la suma hasta un día da exactamente las completas de la ficha técnica a ese corte, aunque haya promociones de parciales o recodificaciones. | `invoke.tablero_calcular` | Tomada |
| DI-50 | **Actualización incremental con marca de agua.** Cada vista pone el rollup al día antes de leerlo: recalcula entero cada día tocado por un evento nuevo (por su fecha y, si trae `llamada_id`, por el día en que se originó la llamada: así entra una reclasificación de AMD que llega días después), más hoy y ayer. La marca avanza solo hasta los eventos registrados hace más de 5 minutos, para no saltear transacciones que confirman tarde. Un candado consultivo por estudio evita dos recálculos simultáneos. Se probó que incremental = reconstrucción = consulta directa. | `invoke.tablero_actualizar` | Tomada |
| DI-51 | **`clasificar_casos` materializa la CTE de reclasificaciones** (migración `0016`). Con 1.500 casos tardaba ~2,4 s por un bucle anidado que recorría el log una vez por disposición de teléfono; ahora ~0,04 s. Es la misma consulta y el mismo resultado (toda la suite de fórmulas y reportes pasa sin cambios), así que no es una versión nueva de fórmulas (regla 12). Medido con estadísticas al día: cada vista del tablero carga en menos de 0,3 s con 1.500 casos, 30 días y unos 14.000 eventos. | `0016`, `test_cada_vista_carga_en_menos_de_3_segundos` | Tomada |
| DI-52 | **El 403 del tablero lo pinta la página.** El hosting es estático y no puede negar `/tablero.html`; la API niega cada endpoint con 403 y la página, si el rol no tiene ninguna vista (el encuestador), muestra «403 · Sin acceso al tablero» con un enlace a su pantalla, sin redirigir. Las pestañas se arman con los mismos roles que la API, y un test de node compara las dos listas. | `web/js/tablero.js`, `web/js/tablero-vistas.js` | Tomada |
| DI-53 | **Valores provisorios de las decisiones abiertas del encargo**: sin rol nuevo (dirección entra como administrador, P-19); el tablero abre en el **operativo completo** (P-20); el ritmo de la proyección se toma de los **últimos 5 días de campo** cerrados, contando como día de campo uno con al menos una llamada (`DIAS_RITMO`, P-21). La exportación a Excel (P-22) se resolvió con DI-54. Los gráficos son SVG dibujados a mano (`web/js/graficos.js`), sin biblioteca. | `invoke/dominio/tablero.py`, `web/js/tablero-vistas.js` | Provisoria |
| DI-54 | **Cada vista del tablero se exporta a Excel** con la misma ruta y `?formato=xlsx`: los mismos roles (el encuestador recibe 403 también acá) y los mismos números, porque el libro se arma con el diccionario que ya devolvió la vista, sin volver a contar. Una hoja por tabla más una «Ficha» con estudio, período y hora del corte; las horas, en la zona del estudio. Las tasas siguen la regla de los 30 casos: con base suficiente, número con formato de porcentaje; con menos, el texto «x de y», y donde hay espacio, numerador y denominador al lado. La ficha técnica sigue siendo la cifra que se entrega al cliente. | `invoke/servicios/tablero_excel.py`, `invoke/api.py`, botón «Exportar a Excel» | Tomada |
| DI-55 | **Una disposición de teléfono es el resultado de una llamada** (C11). `finalizar` sin `llamada_id` responde 400 («devolvé el caso a la cola») antes de tocar nada: antes se salteaba el registro y liberaba el caso intacto, que el asignador volvía a entregar enseguida, y el intento no existía para ningún reporte. En el puesto, «Clasificar» queda apagado mientras `S.llamada` sea nulo, con la explicación al lado; `S.llamada` se conserva después de colgar, así que el flujo normal no cambia. **También se apaga «Empezar encuesta»**, que el encargo no nombra: una entrevista sin llamada terminaría en una clasificación que la API rechaza, y se perdería entera. «Devolver a la cola» queda siempre habilitado. Los intentos ya perdidos no se reconstruyen: la guía de despliegue mide cuántos casos afectó. | `invoke/servicios/estacion.py`, `web/js/estacion-reglas.js` | Tomada |
| DI-56 | **«Teléfono no discable» es un salteo, no un intento** (C11, migración `0017`). Con ese motivo, `caso_liberado` empuja `disponible_desde` a `ocurrido_en + 4 horas` (`invoke.espera_no_discable()`, constante del sistema) si el caso quedó pendiente; un agendado conserva su ventana. El empuje lo hace el disparador de eventos: `aplicar_evento_caso` de `0004` se renombra a `aplicar_evento_caso_0004` y la nueva la llama y agrega el empuje, para no copiar entera la función. Sale del evento y no del reloj, así que `reconstruir_caso_estado` da lo mismo. La base exige que lo haga quien tiene el caso asignado, sin llamada. La lista de la coordinación (`invoke.casos_no_discables`) se arma sobre el log, no sobre la proyección: un caso sale cuando algo lo resolvió después (teléfono agregado, intento clasificado, disposición de encuesta o cierre). La supervisión lo resuelve con «Agregar teléfono» (`invoke.agregar_telefono`, con el control de C9) o «Cerrar caso» con un estado extendido que cierra, con motivo. | `0017`, `invoke/servicios/supervision.py`, pestaña «Teléfonos no discables» | Tomada |
| DI-57 | **El catálogo de propiedades de guía vive en la base, con sus reglas** (C12, migración `0018`). Tres tablas: `propiedad_guia`, `propiedad_categoria` y `caso_propiedad`. La base hace valer la clave como identificador (`^[a-z][a-z0-9_]*$`, única); clave y tipo fijos una vez que hay valores; no borrar lo que tiene valores (se desactiva); un valor por caso y propiedad; la categoría de un valor categórico es de esa propiedad (FK compuesta); y un valor coherente con el tipo, sin texto libre en una categórica. Una propiedad o categoría desactivada no recibe valores nuevos, salvo el caso fuera de marco, que hereda los de su caso origen por un disparador (`caso_hereda_propiedades`), como ya heredaba estrato y área. Las claves de categoría pueden empezar con un dígito (`18_29`); las de propiedad no. | `0018`, `invoke/servicios/propiedades.py` | Tomada |
| DI-58 | **El autor de un cambio de catálogo lo exige la base** (C12). Cada alta, cambio, desactivación, reactivación o baja de una propiedad o categoría escribe una fila en `propiedad_guia_cambio`, con el antes y el después en `jsonb`, desde un disparador `SECURITY DEFINER`. El autor sale de `invoke.autor`, que el servicio fija con `set_config(..., true)` local a la transacción; sin autor, la base rechaza el cambio. La aplicación solo lee el historial, y `scripts/verificar_accesos.py` lo trata como un hecho: falla si algún rol puede modificarlo. Se eligió una tabla propia y no `invoke.evento` porque el catálogo no es de ningún estudio ni de ningún caso, y el log de eventos es la historia de la operación. | `0018`, `scripts/verificar_accesos.py` | Tomada |
| DI-59 | **La carga propone, quien carga confirma** (C12). `POST /api/estudios/{id}/guias/analizar` lee el archivo y no escribe nada. Sin mapeo devuelve cada columna con su destino propuesto (coincidencia de encabezado con clave o etiqueta, sin mayúsculas, tildes, espacios ni signos), sus valores distintos (hasta 300) y la categoría propuesta de cada uno. Con mapeo devuelve la revisión. La carga (`POST …/guias`) aplica solo el mapeo que recibe. **Sin mapeo hace lo de antes**: teléfonos y reservadas por nombre, el resto solo para la ficha, y nunca una sugerencia del catálogo; así el comportamiento de los scripts y de las cargas viejas no cambia. Los valores de la revisión se cuentan sobre las líneas que van a ser un caso. Una numérica acepta coma o punto decimal y nada más: `1.234,5` se informa ilegible en vez de adivinarse. El evento `muestra_cargada` guarda las cuentas de la revisión y el destino de cada columna, base del «recordar el mapeo» (P1, no construido). | `invoke/servicios/muestra.py`, `web/js/admin.js`, `web/js/guia-mapeo.js` | Tomada |
| DI-60 | **El formato del teléfono en pantalla sale de la regla, no de un texto aparte** (C12). `invoke.regla_telefono()` le pregunta a `invoke.telefono_discable` qué largos y qué primeros dígitos acepta, probando de 1 a 15 dígitos con cada primer dígito; `invoke.ejemplos_telefono()` pasa una lista fija de números escritos como los escribe un cliente por la normalización y la regla. La pantalla y los motivos de rechazo de la carga («un número uruguayo tiene 8», «no empieza con 2, 4 o 9») se arman con esas dos. Si la regla cambia, el texto cambia sin tocar la interfaz. | `0018`, `muestra.regla_telefono` | Tomada |
| DI-61 | **Las referencias se validan en el servidor, contra el catálogo tal como está al guardar y al publicar** (C13). `cuestionario.validar_referencias` es lógica pura: recibe la definición y un mapa clave → activa, y recorre cada texto que el puesto muestra (presentación, speech, ayuda, texto de la pregunta, opciones, columnas y filas de grilla). Toda llave `{…}` tiene que ser `{guia.clave}` con una clave que exista y esté activa, `{VAR}` con una variable definida o `{VAR.texto}` de una simple o múltiple; lo demás es un error, incluida una llave sin cerrar. «Variable definida» es lo que el motor ya sabía mostrar: una pregunta, una fila de grilla (`{G.a}`) o el «otro» (`{P.otro}`); rechazarlas habría roto cuestionarios válidos. Guardar devuelve la lista y guarda; publicar responde 422 con la lista en `detalle`, para que el editor la muestre en su lugar. Una pregunta no se puede llamar `guia`. | `cuestionario.py`, `servicios/cuestionarios.py` | Tomada |
| DI-62 | **El motor recibe la guía en dos formas: valores para las expresiones y textos para las referencias** (C13). `Motor(definicion, guia, semilla, guia_textos)` en las dos implementaciones. `guia` lleva la clave de la categoría, el número o el texto, que es lo que compara una condición y no cambia si se corrige una etiqueta; `guia_textos` lleva lo que se muestra: la etiqueta de la categoría y el número tal como vino en el archivo. Las arma una sola función del servidor (`muestra.guia_del_caso`), que usan la ficha del puesto y la validación de la completa. Un valor categórico sin mapear o un número ilegible no tienen valor. Hasta C14 el operando de una expresión se sigue llamando `{"ficha": …}`, pero ya lee los valores de guía. | `cuestionario.py`, `motor.js`, `muestra.guia_del_caso` | Tomada |
| DI-63 | **El reemplazo llega a las opciones y filas desde el motor, no desde cada pantalla** (C13). `opciones()` y `filas()` devuelven copias con el texto ya reemplazado, en Python y en JS, así que el puesto, la vista previa del editor y cualquier otro consumidor las reciben iguales; la batería compartida compara esos textos entre las dos implementaciones. La etiqueta de una opción citada con `{P.texto}` también se reemplaza, un solo nivel: un `{X.texto}` dentro de esa etiqueta no se vuelve a expandir, así no hay ciclos. El reemplazo no se vuelve tolerante: `{ guia.x }` queda tal cual, porque el validador ya impide publicarlo. Una versión publicada no se vuelve a publicar (409). | `cuestionario.py`, `motor.js`, `tests/compartidos/` | Tomada |
| DI-64 | **Las cuotas se evalúan en la base, con una tercera implementación del lenguaje limitada a lo que produce el armador** (C14). El conteo de cuotas es una invariante de la base (regla 3), así que el árbol no se evalúa en Python: `invoke.condicion_eval` (plpgsql) cubre `== != < <= > >= and or not in contiene entre vacio cantidad` (`invoke.condicion_operadores()`), con gemelos de `_numero`, `_igual` y `verdadero` (`expr_numero`, `expr_igual`, `expr_verdadero`). Esa lista es la misma que `SUBCONJUNTO_CUOTAS` en Python y `OPERADORES_ARMADOR` en `condiciones.js`, y un test la cruza con los `case` de las tres implementaciones: si una agrega un operador que las otras no tienen, falla. La batería compartida corre en las tres (en SQL, los casos del subconjunto). `invoke.cuota` tiene un CHECK que rechaza una condición fuera del subconjunto, con una aridad mal, de más de 64 niveles o más de 500 nodos. `entre` es nuevo en las tres, incluye los extremos y es falso si algún argumento no es número. | `0019`, `expresiones.py`, `expresiones.js`, `tests/test_c14.py` | Tomada |
| DI-65 | **Dónde se controla una cuota sale de su condición** (C14). La columna generada `cuota.momento` vale `pool` si la condición no lee ninguna respuesta (`invoke.condicion_variables` vacío) y `entrevista` si lee alguna. Las de pool, llenas, sacan del pool a los casos que las cumplen (`cuotas_pool_llenas` una vez por pedido, `caso_excluido_por_cuota` por caso); reemplazan a `areas_llenas` y `propiedades_llenas`. Las de entrevista dan «Fuera de cuota» como antes, pero se miran recién cuando todas las preguntas que usan tienen respuesta (`?&`): si no, «no contiene» o «no es» cortarían a alguien por una pregunta que no se hizo. Una cuota mixta es de entrevista: sacarla del pool exigiría adivinar la respuesta. **Desempeño**, medido con 20 000 casos y una cuota de pool llena que cumple la mitad: un pedido, 15 ms; sin frescos que entregar, 12 ms; el peor caso, con todos los elegibles dentro de cuotas llenas (el estudio no tiene nada que dar), 0,7 s. Para llegar ahí `caso_guia`, `caso_respuestas` y `caso_excluido_por_cuota` son plpgsql, que guarda el plan por sesión (en SQL, con un agregado, se planifican en cada llamada: 7 s), y la exclusión va sobre `ce.caso_id`, así el planificador la evalúa después de los filtros baratos y no sobre todos los casos de la guía. | `0019` | Tomada |
| DI-66 | **Las cuotas existentes se convierten a su condición, con dos diferencias que siguen al lenguaje** (C14). Área → `{"op": "in", "args": [{"guia": "area"}, …valores]}`; pregunta → `contiene`, o un `or` de `contiene` con varios códigos; propiedad → `in` sobre `{"guia": propiedad}`. Diferencias: (1) una cuota de propiedad lee el catálogo (`caso_propiedad`), no `caso.propiedades`, que desde C12 es solo para la ficha; si el valor era la etiqueta de una categoría pasa a su clave (sin importar mayúsculas), y si no coincide con ninguna queda como estaba; (2) los valores se comparan con la igualdad del lenguaje, así un código `"1"` iguala a la respuesta `1`. Un test arma datos con la base en 0018, aplica 0019 y compara las logradas de cada cuota. `tipo`, `pregunta`, `propiedad` y `valores` quedan sin uso; no se borran en esta migración, para poder volver atrás. | `0019`, `test_las_cuotas_migradas_dan_las_mismas_logradas` | Tomada |
| DI-67 | **El armador dibuja una parte del lenguaje; lo que no sabe dibujar se ve como JSON** (C14). El modelo es un árbol de grupos (Y/O, negable) y condiciones (operando, operador, valores). Al guardar: «no es ninguna de» es `not(in)`, «contiene» con varias opciones es un `or` de `contiene` (y se vuelve a juntar al abrir), «no contiene» es `not` de eso, «cantidad elegida» es una comparación sobre `cantidad`, y un grupo raíz con una sola condición se guarda como la condición sola. Al abrir, `desdeArbol` reconoce solo esas formas; cualquier otra (una cuenta, `si`, un `concat`) devuelve `null` y el editor la muestra en solo lectura, con «Editar como texto». Así lo escrito a mano antes no se pierde ni se reescribe. No hay «contiene» de texto (subcadena): el lenguaje no lo tiene, y agregarlo es un operador nuevo en las tres implementaciones y la batería; para texto se ofrece «es alguna de». La lectura en castellano sale del mismo modelo, no de un texto guardado aparte. | `web/js/condiciones.js`, `web/js/armador.js`, `tests/js/condiciones.test.mjs` | Tomada |
| DI-68 | **El operando es `{"guia": clave}`, se valida contra el catálogo, y `estrato` y `area` son reservadas** (C14). `{"ficha": …}` deja de existir como operando, igual que `{ficha.x}` en los textos (C13): una condición que lo usa no se guarda. Las claves que lee una condición del cuestionario se validan con las referencias (C13, DI-61), con el lugar y el campo («mostrar solo si», «flujo, regla 2», «validación 1»); las de una cuota, al guardarla (422). `estrato` y `area` son columnas del caso que el armador ofrece como si fueran propiedades: `muestra.guia_del_caso` y `invoke.caso_guia` las agregan, un test compara las dos, y el catálogo no acepta una propiedad con ese nombre (CHECK y 422), porque si no habría dos cosas con la misma clave. | `cuestionario.py`, `muestra.py`, `propiedades.py`, `0019` | Tomada |
| DI-69 | **La vista previa de una cuota cuenta la muestra cargada, solo si se controla antes de discar** (C14, P1). `POST /api/estudios/{id}/cuotas/vista-previa` cuenta los casos de origen marco que cumplen la condición (`invoke.cuota_vista_previa`), resuelve el objetivo si viene como porcentaje y avisa si es mayor que lo que hay. No impide guardar: puede faltar cargar otra guía. Una cuota que lee respuestas no tiene vista previa: cuántos caen depende de la entrevista. | `cuotas.vista_previa`, `admin.js` | Tomada |

### Hallazgos de la validación contra Asterisk real

El código de telefonía se había escrito contra la documentación de ARI. Se corrió dos veces contra Asterisk real, con la configuración renderizada igual que en producción: primero contra Asterisk 20.6 (Ubuntu 24.04) y después contra Asterisk 22.5.2 (Ubuntu 26.04), la versión de producción (ADR-013). Aparecieron estos problemas, todos corregidos. Resultado final en las dos versiones: `scripts/probar_pbx.py`, 44 de 44.

| Hallazgo | Efecto | Corrección |
| --- | --- | --- |
| **Asterisk 20.6** | | |
| `noload => manager.so` no apaga AMI: el módulo es parte del núcleo | AMI quedaba en su configuración por defecto | `manager.conf` con `enabled = no` |
| `res_pgsql.conf` sin la sección `[general]` | Realtime no conectaba: ningún puesto podía registrarse | Sección `[general]` y usuario `asterisk_rt_login` |
| `sorcery.conf` sin las fuentes de archivo | El trunk y los transportes de `pjsip.conf` desaparecían al activar realtime | Fuente `config` antes de `realtime` para cada objeto |
| `chan_sip` y `chan_pjsip` cargados juntos | Peleaban por 5060 | `chan_sip` y los demás canales en `noload` |
| CDR y CEL activos | Ruido en el log y un segundo registro de llamadas | Apagados (ADR-002) |
| Canales que no son llamadas (patas, snoop) | Hechos de llamada sobre ids que no existen | DI-35 |
| Originar al dialplan para el AMD | Se perdía la atención: el caso quedaba como no contesta | DI-31 |
| `Busy()` del laboratorio devolvía causa 0 | El ocupado se registraba como falla técnica | El laboratorio usa `Hangup(17)`, la causa que manda la red real |
| Corte inmediato en el abandono | La persona no oía el mensaje | DI-33 |
| Caso pendiente en otro estudio | El encuestador arrastraba un caso de un estudio a otro | DI-34 |
| `CREATE OR REPLACE` de una función `SECURITY DEFINER` | Perdía el atributo y la aplicación no podía asignar | La migración `0012` lo vuelve a fijar; queda como regla para las próximas |
| `envsubst` sin lista | Dialplan roto en silencio | DI-36 |
| **Asterisk 22.5** | | |
| Sin init, nadie crea `/var/run/asterisk` | El contenedor no arrancaba | Lo crea `entrypoint.sh` |
| El paquete de Ubuntu 26.04 no trae `/var/spool/asterisk/recording` | ARI respondía 500 al grabar: llamadas sin grabación | Lo crea `entrypoint.sh` |
| `res_pjsip_mwi` consulta la columna `mailboxes` de los endpoints realtime al arrancar | Error de la base en cada arranque | MWI fuera (no hay buzones) |
| El paquete ya no trae música en espera; `users.conf`, ADSI y STIR/SHAKEN generan advertencias | Ruido en el log | Módulos fuera y `users.conf` borrado en la imagen. El arranque queda sin errores ni advertencias |
| **Primer despliegue en Google Cloud (3 de diciembre de 2026)** | | |
| `cargar_entorno.sh` salía con 1 en modo producción | El servicio del PBX no arrancaba nunca | DI-37 |
| Asterisk no completa el TLS con una base que lo exige | Realtime no conectaba; se bajó el cifrado de la base como provisorio | DI-38 |
| `read -rsp` en zsh y marcadores `<…>` en los comandos | Un secreto sin crear y comandos que fallan al pegarlos | DI-39 |
| La prueba usaba la CLI de Asterisk del host | No servía con el PBX en un contenedor | `LAB_ASTERISK_CLI` en `scripts/probar_pbx.py` |
| **Despliegue completo y prueba de punta a punta (4 de diciembre de 2026)** | | |
| `firebase deploy` sin `--project` con `$PROYECTO` vacío | El despliegue apuntó a otro proyecto de la organización; se abortó a mano | DI-40 |
| `web/js/config.js` versionado y sin excluir | Los valores de producción quedaron en el repositorio | DI-41 |
| Clave inicial de menos de 6 caracteres | «Error interno»; la causa solo en el log de Functions | DI-42 |
| `_sala-X.` no acepta un id de un dígito | Ningún puesto de un despliegue nuevo conectaba su audio: no se podía llamar | DI-43 |
| El número se discaba como venía en la muestra, y sin `+` | Con espacios, pjsip no armaba el INVITE; sin espacios, Twilio respondía `32101` | DI-44 |
| `ps_aors` sin la columna `contact` | ERROR de `res_config_pgsql` en cada enumeración de contactos | DI-45 |
| **Laboratorio de la segunda tanda** | | |
| Crear el puente `puesto-<id>` que Asterisk ya tiene da 409 | Tras reiniciar `ari`, el puesto que reconecta queda sin audio | DI-46 |
| `core reload` quita los canales de log agregados por la CLI | La comprobación del log quedaba vacía y pasaba siempre | La prueba lee el `messages.log` del paquete para la recarga |

Las cuatro del primer despliegue tienen la misma causa: el laboratorio corría siempre en modo laboratorio y contra una base sin TLS, y nadie probaba los comandos del documento. Ahora la base del laboratorio exige TLS, `cargar_entorno.sh` tiene su prueba en los dos modos y los bloques del documento se revisan en CI.

Las de la segunda tanda tienen dos causas. C8, C9 y C10 son el mismo hueco que C1 a C4: el laboratorio no recorría el camino de producción, porque creaba los puestos después de los usuarios (ids de dos dígitos), discaba por un canal `Local/` que acepta cualquier texto y nunca enumeraba contactos. C5 a C7 son errores de quien despliega o administra que el sistema no rechazaba a tiempo: fallaban lejos de donde se cometían, o no fallaban. Ahora el laboratorio arranca con una base nueva, disca en E.164 desde una muestra escrita como la escribe un cliente y lee el log del PBX, y el paso 12.3 se verifica antes de tocar nada.

## Pendientes

Ninguno bloquea arrancar la prueba de audio; algunos sí bloquean el piloto.

| # | Pendiente | Quién | Bloquea |
| --- | --- | --- | --- |
| P-01 | Integración con Asterisk: **validada en el laboratorio** (originar, timbre, AMD, puentes, snoop, grabación y subida, abandono, reinicio de `ari`, dialplan de puestos de un dígito, discado en E.164 y recarga sin errores: 53 de 53, con la base exigiendo TLS como Cloud SQL). Falta lo que el laboratorio no puede simular: el trunk del proveedor (0.3 de la guía de despliegue) y el audio de un navegador real (SIP.js, ICE, DTLS-SRTP, TURN y Opus negociado), con los puntos 8 a 10 del paso 14 de la guía de despliegue. | Sistemas | Piloto |
| P-02 | Prueba de audio de una semana con 3 o 4 encuestadores: medir pérdida, jitter y proporción por TURN (ya se registran en `calidad_red`) y decidir el codec de ADR-004. | Sistemas y campo | Piloto |
| P-03 | Valores por defecto de investigación: topes de intentos (DI-06), tratamiento de la abandonada (DI-05), clasificación de "No aplica" (DI-07) y tasa de contacto (DI-19). | Investigación | Reporte al cliente |
| P-04 | Columna de equivalencias con el CDR actual: se completa en `disposicion_*.equivalente_cdr` listando los valores distintos del CDR de estudios reales. | Sistemas | Tablero unificado |
| P-05 | ~~Subida de grabaciones al bucket.~~ **Cerrado** por el encargo de cierre (H2, DI-26). Queda abierta la retención: ver P-11. | — | — |
| P-06 | Mensaje de audio `invoke-disculpas` para llamadas abandonadas (texto y grabación). El PBX de producción no arranca sin él (DI-33). | Investigación | Fase 2 |
| P-07 | Transferencia de llamada: el botón no existe y el comando responde "no soportado". Definir si el piloto la necesita. | Campo | — |
| P-08 | Fecha de renovación y costo anual de la licencia actual (supuestos 1 y 2 del PRD): convierten el proyecto en un caso de negocio con fecha. | Dirección | Presupuesto |
| P-09 | Cotejar con `paneles` las convenciones de despliegue (nombres de secretos, scripts de verificación) que no se pudieron leer. | Sistemas | — |
| P-10 | Línea base defendible: más estudios, fin de semana y franja de tarde sobre la solución actual, antes de cortarla. | Campo | Criterio de salida de Fase 0 |
| P-11 | Plazo de retención de las grabaciones. Con todas las llamadas grabadas son del orden de 25 GB por mes de operativo a sala llena, acumulativos. Se aplica como regla de ciclo de vida del bucket (`docs/despliegue.md`, paso 5). | Equipos | Cierre de H2 en producción |
| P-12 | Qué encuestadores arrancan con Opus habilitado, si alguno. El valor por defecto es ninguno hasta que la prueba de audio (P-02) diga lo contrario. | Campo | — |
| P-13 | Confirmar cómo se declara al cliente un «No volver a llamar»: el diccionario lo clasifica como elegibilidad desconocida (UD) y no como rechazo; con `e = 1` la tasa de respuesta no cambia, pero la de rechazo sí. Está implementado según el documento de fórmulas. | Investigación | Primer informe con tasas |
| P-14 | La política de casos fuera de marco (control 3) todavía dice que las completas derivadas "entran con prioridad al muestreo de grabación". Con H2 ya no hay muestreo: conviene actualizar el texto a "revisión prioritaria de su grabación", que es lo que hace el sistema. | Investigación | — |
| P-15 | ~~Pasar el PBX a Asterisk 22 LTS.~~ **Cerrado**: el PBX usa Asterisk 22 de Ubuntu 26.04 (ADR-013), validado 44 de 44. | — | — |
| P-17 | Números que no son uruguayos. La muestra solo acepta los que normalizan a ocho dígitos que empiezan con 2, 4 o 9 (DI-44); un estudio con números de otro país, o con servicios especiales, necesitaría otra regla en `telefono_discable` y otra plantilla de trunk. Además: el número de la traza de C9, `598 99 980 5351`, tiene nueve dígitos después del 598, así que hoy se rechaza al cargarlo; conviene confirmar contra la muestra original si estaba mal escrito. | Investigación y sistemas | — |
| P-16 | Reportar al proyecto Asterisk el defecto de `res/res_config_pgsql.c`: al fallar una conexión registra `PQresultErrorMessage(NULL)`, que siempre es una cadena vacía, en lugar de `PQerrorMessage(pgsqlConn)`. Deja sin diagnóstico cualquier falla de conexión a Postgres. No bloquea nada (DI-38). | Sistemas | — |
| P-18 | Los comandos de `invoke.comando_telefonia` no vencen: si `ari` está caído cuando el pacer o un puesto encola una llamada, `ari` la disca al volver, aunque hayan pasado horas. `scripts/infra.sh` lo evita al apagar (DI-47), pero una caída de `ari` no. Decidir un vencimiento (por ejemplo, un comando de más de un minuto se marca `vencido` con su evento) es una invariante y va en la base. | Desarrollo | — |
| P-19 | Acceso de dirección al tablero: ¿alcanza con que entre como administrador, o hace falta un rol de solo lectura (`lectura_direccion`) que abra únicamente la vista Resumen, sin nombres de encuestadores ni poder crear estudios? Hoy entra como administrador (DI-53). | Dirección | — |
| P-20 | Período por defecto del tablero: hoy abre en el operativo completo (DI-53). Si se prefiere el día en curso o los últimos 7 días, es un cambio de una línea en `web/js/tablero-vistas.js`. | Coordinación de campo | — |
| P-21 | Días sobre los que se calcula el ritmo de la proyección de cierre: 5 días de campo (DI-53). Es una convención de investigación; se cambia en `DIAS_RITMO`. | Investigación | — |
| P-22 | ~~Exportar las vistas del tablero a Excel.~~ **Cerrado**: cada vista se baja como libro de Excel (DI-54). | — | — |

## Encargo de cierre de la Fase 1

Estado de los puntos de `specs/INVOKE 2 — Encargo de cierre de la Fase 1.md`.

| # | Punto | Estado | Dónde | Verificación |
| --- | --- | --- | --- | --- |
| D1 + H4 | Opus activado en todos los puestos; códec por encuestador | Cerrado. En el laboratorio, el endpoint realtime de cada puesto ofrece `alaw,ulaw` u `opus,alaw,ulaw` según su configuración; falta ver la negociación en un navegador real (P-01) | `0009`, `credenciales.rotar_sip`, administración de usuarios, consola | `test_codec_g711_por_defecto_y_opus_por_puesto`; `scripts/probar_pbx.py` |
| D2 | El traductor de ARI perdía el estado al reiniciar | Cerrado | `services/ari/traductor.py`, `PuertoReal.estado_llamada` | `test_reinicio_con_llamada_conectada_no_inventa_un_no_contacto`, `test_estado_llamada_desde_la_base` |
| D3 | `llamada_timbrando` no se emitía | Cerrado | `Traductor.registrar_originada` | `test_timbre_se_emite`, `test_timbre_despues_de_reiniciar_y_canales_ajenos` |
| H2 | Grabar todas las llamadas y subirlas al bucket | Cerrado; falta definir la retención (P-11) | `0009`, `0010`, `services/ari/grabaciones.py` | `tests/test_grabaciones.py` |
| H3 | Orden aleatorio reproducible e indexado | Cerrado | `0010`, `muestra.cargar_guia` | `test_semilla_reproduce_el_orden`, `test_el_pool_lee_el_indice` |
| H1 | Mezcla de frescos y reintentos | Cerrado | `0010`, consola | `test_mezcla_de_frescos_sorteada_en_cada_pedido` (1.000 pedidos, ±3 puntos), `test_si_la_poblacion_sorteada_esta_vacia_se_usa_la_otra`, `test_pacer_mezcla_y_graba` |
| D4 | Tres rutas del puesto sin control de propiedad | Cerrado (y una cuarta: evaluar cuotas) | `estacion._exigir_caso_propio` | `test_el_puesto_no_toca_casos_ajenos` |
| D5 | Los reportes no leían el diccionario | Cerrado | `0011` | `test_los_reportes_leen_el_diccionario_del_estudio`, `test_literales_que_quedan` |
| M1–M5 | Menores | Cerrados | ver DI-30; `.DS_Store` fuera del repositorio | `test_definicion_anidada_de_mas_da_error_y_no_revienta`, casos de profundidad en la batería compartida, `test_errores_inesperados_y_pool_agotado_son_respuestas`, `test_sala_solo_recalcula_los_estudios_que_cambiaron` |

## Correcciones del primer despliegue

Estado de los puntos de `specs/INVOKE 2 — Correcciones del primer despliegue.md`.

| # | Punto | Estado | Dónde | Verificación |
| --- | --- | --- | --- | --- |
| C1 | `cargar_entorno.sh` sale con 1 en producción | Cerrado | DI-37 | `tests/test_infra_pbx.py` (los dos modos, código de salida, secreto ilegible o vacío) |
| C2 | El PBX no habla TLS con Cloud SQL | Cerrado en el repositorio; falta aplicarlo en la VM desplegada (`docs/aplicar-correcciones-primer-despliegue.md`) | DI-38 | Laboratorio con base que exige TLS: 46 de 46, con las comprobaciones «la base exige TLS» y «Asterisk conectado por el proxy local». En GCP: 8.4 y 8.6 |
| C3 | `read -rsp` no funciona en zsh | Cerrado | DI-39 | `tests/test_despliegue_doc.py` |
| C4 | Marcadores `<…>` leídos como redirección | Cerrado | DI-39 | `tests/test_despliegue_doc.py` |
| Pruebas | Laboratorio con TLS obligatorio y prueba de `cargar_entorno.sh` | Cerrado, y también la revisión de los bloques del documento (que el encargo dejaba para después) | Apéndice A, `tests/` | — |

## Correcciones del despliegue, segunda tanda

Estado de los puntos de `specs/INVOKE 2 — Correcciones del despliegue, segunda tanda.md`. Para aplicarlas en el entorno ya desplegado: `docs/aplicar-correcciones-segunda-tanda.md`.

| # | Punto | Estado | Dónde | Verificación |
| --- | --- | --- | --- | --- |
| C5 | El despliegue de Functions y Hosting puede irse a otro proyecto | Cerrado | DI-40 | `tests/test_desplegar_web.py`: sin `PROYECTO`, con `gcloud` en otro proyecto o sin `python3.12` falla sin escribir el `.firebaserc` ni llamar a `firebase`; imprime el destino; ningún `firebase` de las guías sin `--project` |
| C6 | `web/js/config.js` versionado | Cerrado | DI-41 | `test_config_js_no_esta_en_el_repositorio`; el 12.3 se niega con el archivo faltante, con valores de ejemplo o de otro proyecto |
| C7 | Clave corta → «error interno» | Cerrado | DI-42 | `test_clave_inicial_corta_da_400_sin_tocar_firebase` |
| C8 | El dialplan rechaza a los puestos de un dígito | Cerrado | DI-43 | `tests/test_dialplan.py` (ids de 1 a 4 dígitos, rechazo de `p7` marcando `sala-9`); laboratorio: `dialplan show` de `sala-1`, `sala-12` y `sala-123`, rechazo con `Hangup(21)` en el log y encuestadora `p1` |
| C9 | El número se disca como está en la muestra | Cerrado | DI-44 | `tests/test_discado.py`: `099 123 456`, `+598 99 123 456` y `0059899123456` dan `PJSIP/+59899123456@trunk`, por la llamada manual y por el pacer; teléfonos no discables informados al cargar. Laboratorio: la muestra trae `099 000 001` y la red simulada lo atiende como `+59899000001` |
| C10 | `ps_aors` sin `contact` | Cerrado | DI-45 | Laboratorio: recarga y `pjsip show` de aors, contacts, endpoints y auths sin ERROR (falla si se quita la columna); `test_accesos` |
| Menor | `python3.12` falla de forma críptica | Cerrado | `docs/despliegue.md`, 0.2; DI-40 | `test_sin_python312` |

**El documento de despliegue se recorrió de punta a punta una vez**, en diciembre de 2026, con el despliegue real de `invoke-equipos` (3 y 4 de diciembre). De ahí salieron estas diez correcciones: C1 a C4 en la primera tanda y C5 a C10 en la segunda, más DI-46, que encontró el laboratorio al verificarlas. `docs/despliegue.md` tiene hoy siete correcciones de procedimiento encima de la versión con la que se hizo ese despliegue (C1 a C7), y C8 a C10 cambian el dialplan, el discado y el esquema. El laboratorio pasa 53 de 53, pero un recorrido completo de punta a punta, con un proyecto nuevo, todavía no se hizo con esta versión: el próximo despliegue de cero es esa prueba.


## Tablero propio de operativos (Fase 2)

Estado de los criterios de aceptación de `specs/INVOKE 2 — Tablero propio de operativos (Fase 2).md`. Endpoints: `GET /api/estudios/{id}/tablero/operativo`, `…/sala` (con `desde` y `hasta`, AAAA-MM-DD en la zona del estudio), `…/muestra` y `GET /api/tablero/resumen`. Página: `web/tablero.html`.

| Criterio | Estado | Dónde | Verificación |
| --- | --- | --- | --- |
| Cada número coincide con los reportes o la consola para el mismo período | Cumplido | DI-48, DI-49 | `test_operativo_coincide_con_los_reportes` (abandono del período y de cada día, descartadas, contactabilidad por franja, reparto de frescos, completas al cierre de cada día), `test_sala_coincide_con_productividad`, `test_muestra_coincide_con_la_ficha_y_las_cuotas`, `test_resumen_una_fila_por_operativo_sin_nombres` |
| Rollup reconstruido = consulta directa, con función de reconstrucción | Cumplido | DI-50 | `test_rollup_igual_al_log_y_a_la_reconstruccion`, con una reclasificación de AMD tardía y una promoción de parcial |
| `verificar_accesos` pasa; la aplicación no escribe el rollup | Cumplido | `db/accesos_esperados.txt` | `test_accesos`, `test_la_aplicacion_no_escribe_el_rollup` |
| Abandono real y reportado juntos; descartadas aparte | Cumplido | vista Operativo | revisión en navegador; `test_operativo_coincide_con_los_reportes` |
| N escalonado con el motivo de cada `pacer_ajuste` | Cumplido | `graficos.escalonesN` | `tests/js/tablero.test.mjs` (el camino solo tiene tramos H y V), `test_n_vigente_escalonado_con_motivo` |
| Cooperación y completas por hora en la misma tabla, regla de los 30 casos | Cumplido | vista Sala | `test_sala_coincide_con_productividad` |
| El encuestador recibe 403 | Cumplido | DI-52 | `test_cada_vista_para_su_audiencia` (API), `tests/js/tablero.test.mjs` (pestañas) |
| 1.500 casos y 30 días: cada vista en menos de 3 s | Cumplido | DI-51 | `test_cada_vista_carga_en_menos_de_3_segundos` |
| Suite verde | Cumplido | — | `pytest -q`, `node --test tests/js/*.test.mjs`, `tsc -p .` |
| Manual: secciones del tablero en investigador y supervisor | Cumplido, y también en administrador | `docs/manual.md` | — |
| Exportación a Excel (decisión abierta, P-22) | Cumplido | DI-54 | `test_excel_operativo_lleva_los_numeros_de_la_vista`, `test_excel_sala_muestra_y_resumen`, la matriz de roles también con `formato=xlsx`; en Chromium, el botón baja las cuatro vistas |

Decisiones abiertas del encargo: P-19 a P-21 siguen con los valores provisorios de DI-53; P-22 (exportación) quedó resuelta con DI-54.

Para desplegarlo en el entorno ya instalado: `docs/DESPLIEGUE - tablero de operativos.md`.

## C11: clasificar sin llamada pierde el intento

Estado de los criterios de aceptación de C11 en `specs/INVOKE 2 — C11 clasificar sin llamada pierde el intento.md`.

| Criterio | Estado | Dónde | Verificación |
| --- | --- | --- | --- |
| `finalizar` sin `llamada_id` responde 400, nombra la salida y no escribe ningún evento | Cumplido | DI-55 | `test_finalizar_sin_llamada_responde_400_y_no_escribe_nada` (cuenta los eventos antes y después), `test_api_finalizar_sin_llamada` |
| «Clasificar» deshabilitado sin llamada, con la explicación al lado | Cumplido | DI-55 | `tests/js/estacion.test.mjs`; en Chromium contra el servidor local |
| «Devolver a la cola» siempre habilitado | Cumplido | DI-55 | `tests/js/estacion.test.mjs`; en Chromium |
| Después de colgar, «Clasificar» sigue habilitado | Cumplido | DI-55 | `puedeClasificar` con la llamada terminada; `test_la_llamada_terminada_se_sigue_clasificando` |
| originar → clasificar 6 → pedir: `intentos = 1`, `ultima_disp_tel = 6`, `disponible_desde` futuro y otro caso | Cumplido | — | `test_originar_clasificar_6_y_pedir_entrega_otro_caso` |
| «Teléfono no discable»: empuja `disponible_desde` y lista el caso para la coordinación | Cumplido | DI-56 | `test_telefono_no_discable_empuja_el_caso_y_lo_lista` (con la reconstrucción de la proyección), `test_la_base_valida_el_salteo_por_no_discable`, `test_rutas_de_la_lista_por_rol` |
| El laboratorio del Apéndice A recorre clasificar sin llamada | Cumplido | `scripts/probar_pbx.py` | 57 de 57 en Asterisk 22.5.2, con la base exigiendo TLS |
| Suite verde | Cumplido | — | `pytest -q`, `node --test tests/js/*.test.mjs`, `tsc -p .` |
| Manual: no se clasifica sin llamar, y la salida | Cumplido, y también la lista en el capítulo del supervisor | `docs/manual.md` | — |

Para desplegarlo en el entorno ya instalado: `docs/DESPLIEGUE - C11 clasificar sin llamada pierde el intento.md`.

## C12: catálogo de propiedades de guía

Estado de los criterios de aceptación de C12 en `specs/INVOKE 2 — C11 clasificar sin llamada pierde el intento.md`.

| Criterio | Estado | Dónde | Verificación |
| --- | --- | --- | --- |
| La base rechaza una clave con mayúsculas, tildes o espacios, y cambiar clave o tipo con valores | Cumplido | DI-57 | `test_la_clave_es_un_identificador`, `test_clave_y_tipo_fijos_con_valores_y_no_se_borra`, `test_rutas_por_rol` (422 con el nombre de la restricción) |
| Con valores no se borra; desactivada deja de ofrecerse y conserva lo cargado | Cumplido | DI-57 | `test_clave_y_tipo_fijos_con_valores_y_no_se_borra`, `test_desactivada_deja_de_ofrecerse_y_conserva_lo_cargado` |
| Una columna `Departamento` propone `departamento` y no se aplica hasta confirmar | Cumplido | DI-59 | `test_propone_y_no_aplica_hasta_que_se_confirma`; en Chromium, la guía no existe hasta «Confirmar carga» |
| Un valor categórico fuera del catálogo aparece en la revisión con sus filas, y el caso queda sin valor | Cumplido | DI-59 | `test_la_revision_antes_de_confirmar`, `test_sin_mapear_queda_sin_valor_y_el_crudo_se_guarda_siempre` |
| Un teléfono de 9 dígitos se muestra con su línea antes de confirmar | Cumplido | DI-60 | `test_la_revision_antes_de_confirmar`; en Chromium |
| El valor crudo se guarda siempre | Cumplido | DI-57 | `valor_crudo NOT NULL`; `test_sin_mapear_queda_sin_valor_y_el_crudo_se_guarda_siempre` |
| `verificar_accesos.py` pasa con las tablas nuevas | Cumplido | DI-58 | `tests/test_accesos.py` y el verificador contra una base nueva; el historial cuenta como hecho |
| Autor y fecha de cada cambio; el investigador lo ve en modo lectura | Cumplido | DI-58 | `test_cada_cambio_queda_con_autor_y_fecha`, `test_rutas_por_rol`; en Chromium con un usuario solo investigador |
| Manual: catálogo, carga con mapeo y revisión | Cumplido | `docs/manual.md` | — |

**Lo que queda para las partes siguientes del pedido.** Hasta C13, el cuestionario siguió referenciando `{ficha.x}`, que leía lo cargado «solo para la ficha» (C13 lo reemplaza por `{guia.x}`); hasta C14, las cuotas por propiedad también. Las propiedades de guía se ven en la ficha del puesto desde ahora. P1 (recordar el mapeo, remapear sin recargar) y P2 (propiedades derivadas) no se construyeron; el modelo no impide ninguna de las dos.

## C13: referencias del cuestionario que no se pueden escribir mal

Estado de los criterios de aceptación de C13 en `specs/INVOKE 2 — C11 clasificar sin llamada pierde el intento.md`.

| Criterio | Estado | Dónde | Verificación |
| --- | --- | --- | --- |
| Publicar con `{guia.ciudad }` falla y el error dice dónde está | Cumplido | DI-61 | `test_un_espacio_antes_de_la_llave_no_se_publica_y_dice_donde`; en Chromium, la tabla con ubicación y campo |
| Publicar con `{ficha.ciudad}` falla | Cumplido | DI-61 | `test_ficha_ya_no_existe`; en Chromium |
| `{guia.ciudad}` publica si `ciudad` existe y está activa, y falla si está desactivada | Cumplido | DI-61 | `test_guia_publica_si_la_propiedad_existe_y_esta_activa` |
| «Insertar propiedad de guía» pega en la posición del cursor en los cinco tipos de campo | Cumplido | `editor.js`, `referencias.js` | `tests/js/referencias.test.mjs`; en Chromium: speech y ayuda de pantalla, presentación, texto de la pregunta, opción y filas de grilla |
| Una referencia en la ayuda, una opción y una fila de grilla se reemplaza en el puesto, y la batería compartida lo verifica en las dos implementaciones | Cumplido | DI-63 | `tests/compartidos/cuestionario.json` (presentación, ayuda, opciones, filas y lo que queda sin reemplazar), en `test_compartidos.py` y `compartidos.test.mjs`; en Chromium, el puesto |
| Una categórica muestra la etiqueta de la categoría, no su clave | Cumplido | DI-62 | `test_una_categorica_muestra_la_etiqueta_y_la_condicion_ve_la_clave`; en Chromium, «Buenas tardes» con la categoría `tarde` |
| P1: la activación avisa si ninguna guía carga una propiedad citada, sin bloquear | Cumplido | `estudios.propiedades_sin_cargar` | `test_activar_avisa_si_ninguna_guia_carga_la_propiedad` |
| Manual: referencias, selector, validación | Cumplido | `docs/manual.md` | — |

**Lo que cambia para lo que ya está.** El cuestionario de ejemplo y la semilla de desarrollo usan `{guia.x}` y cargan sus propiedades en el catálogo. En producción no hay cuestionarios en uso real (no-objetivo del encargo): uno con `{ficha.x}` se puede seguir abriendo y guardando como borrador, y no se publica hasta corregirlo.

## C14: un solo armador de condiciones, y las cuotas son una condición

Estado de los criterios de aceptación de C14 en `specs/INVOKE 2 — C11 clasificar sin llamada pierde el intento.md`.

| Criterio | Estado | Dónde | Verificación |
| --- | --- | --- | --- |
| «Mostrar esta pregunta solo si segmento es Privado» se arma eligiendo la propiedad y la categoría, sin escribir nada, y funciona en el puesto | Cumplido | DI-67, DI-68 | `tests/js/condiciones.test.mjs`; en Chromium: se arma desde el buscador, se publica, y en el puesto la pregunta aparece para un caso Privado |
| Una cuota «edad entre 18 y 29» cuenta a quien tiene 18 y a quien tiene 29, y no a quien tiene 30 | Cumplido | DI-64 | `test_una_cuota_entre_18_y_29_cuenta_los_dos_extremos`; los casos de `entre` en la batería compartida |
| Un grupo O negado dentro de un grupo Y se arma, se guarda, se reabre idéntico y se lee bien en castellano | Cumplido | DI-67 | `tests/js/condiciones.test.mjs`, `test_un_grupo_o_negado_se_guarda_y_vuelve_identico`; en Chromium, en el editor |
| Una cuota solo por propiedades, llena, saca del pool a los casos que la cumplen | Cumplido | DI-65 | `test_una_cuota_de_pool_llena_saca_del_pool_a_los_que_la_cumplen` |
| Una cuota mixta no saca a nadie del pool y produce «Fuera de cuota» durante la entrevista | Cumplido | DI-65 | `test_una_cuota_mixta_no_saca_a_nadie_del_pool_y_corta_en_la_entrevista`, `test_una_negacion_espera_a_que_la_pregunta_tenga_respuesta` |
| El evaluador SQL pasa la batería compartida del subconjunto, y un test falla si una implementación agrega un operador que las otras no tienen | Cumplido | DI-64 | `test_el_evaluador_sql_pasa_la_bateria_compartida`, `test_las_tres_implementaciones_tienen_los_mismos_operadores`, `test_la_base_no_evalua_un_operador_fuera_del_subconjunto` |
| Las cuotas existentes, migradas, dan las mismas logradas | Cumplido | DI-66 | `test_las_cuotas_migradas_dan_las_mismas_logradas` (base en 0018, datos, 0019) |
| El editor ya no ofrece la condición simple a mano ni muestra el JSON por defecto | Cumplido | DI-67 | En Chromium: ni el campo de la condición simple ni el de JSON; «Ver JSON» y «Editar como texto» a pedido |
| P1: vista previa de cuántos casos caen y aviso de cuota imposible | Cumplido | DI-69 | `test_vista_previa_avisa_de_una_cuota_imposible`; en Chromium |
| Manual: armador, cuotas como condición, vista previa | Cumplido | `docs/manual.md` | — |

**Lo que cambia para lo que ya está.** Las cuotas se convierten solas (DI-66). Un cuestionario vigente con `{"ficha": …}` en una condición deja de funcionar en el puesto, porque el evaluador ya no acepta ese operando: la guía de despliegue tiene la consulta para encontrarlos antes de migrar (en producción no hay cuestionarios en uso real). La semilla de desarrollo y el cuestionario de ejemplo usan `{"guia": …}`.

## Trazabilidad por fase

| Fase | Estado | Qué hay |
| --- | --- | --- |
| 0 | Cargada | Diccionario v1 y fórmulas v1 en la base (`0002`), con un test por decisión del documento de fórmulas. Falta la línea base completa (P-10). |
| 1 — núcleo | Construida | Telefonía ARI, puesto con SIP.js y prueba de audio, consola con calidad de red y escucha, motor y editor de cuestionario, muestra, cuotas, log de eventos, reportes del piloto, exportación .sav, CSV y Excel, y vista CDR. |
| 2 — power | Lógica | Inversión del orden, reserva de casos, abandono, N desde la tasa de contacto, indicadores en la consola y control de N. Calibrar con datos reales. Tablero propio de operativos sobre el log (vistas Operativo, Sala, Muestra y cuotas, Resumen). |
| 3 — predictivo | Lógica | Lazo asimétrico sobre abandono real en ventana deslizante, caída a power con menos de 8 agentes, y revisión de AMD (31 → 32) con su tasa de error. |
| 4 | Puerta abierta | La frontera de participante existe, el cuestionario corre sin interfaz y el asignador discrimina por tipo. No se construye nada más, por diseño. |
