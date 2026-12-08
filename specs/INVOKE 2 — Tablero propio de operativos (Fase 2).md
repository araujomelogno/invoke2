# INVOKE 2 — Tablero propio de operativos (Fase 2)

Dec 7, 2026 · @Equipos

Encargo para Claude Code. El tablero propio sobre el log de eventos es el único entregable de código que el PRD pide y que no está implementado en las fases 1, 2 y 3. Reemplaza al tablero de productividad de Cowork para los estudios que corran en INVOKE 2, se mira en diferido por operativo, y sirve a cuatro audiencias con distinto nivel de detalle.

## Por qué hace falta

Es el único entregable de código que el PRD pide para las fases 1, 2 y 3 y que no está implementado. Verificado contra el repositorio en `fdeb79f`: la palabra «tablero» aparece en la documentación y en ningún archivo de `web/` ni de `invoke/`. Las cinco páginas que existen son ingreso, puesto, supervisión, administración y editor.

El PRD lo justifica en una línea: los indicadores que la Fase 2 agrega **no se pueden expresar en forma de CDR**. Un CDR tiene una fila por llamada, y estos tres no son atributos de una llamada:

| Indicador | Por qué no cabe en un CDR |
| --- | --- |
| Abandono en ventana deslizante | Es una propiedad del discador en un intervalo, no de una llamada. Depende de cuántas se abandonaron **y** cuántas se conectaron en los mismos 30 a 60 minutos |
| N vigente | Es el estado del pacer en el tiempo. Vive en los eventos `pacer_ajuste`, con su motivo, y cambia sin que ocurra ninguna llamada |
| Llamadas descartadas | Son llamadas que el sistema cortó **antes** de que atendieran porque la sala se vació. No son intentos ni abandonos, y el CDR no tiene dónde ponerlas |

A eso se suma la calibración del detector de contestador, que la Fase 3 necesita: sale de eventos `reclasificacion_amd` que un supervisor genera **después** de escuchar la grabación, días más tarde que la llamada.

Hoy esos cuatro números se ven en vivo en la consola de supervisión, y solo ahí. Cuando el operativo termina, no queda ninguna pantalla que los muestre en serie de tiempo, acumulados, ni comparables entre franjas horarias.

## Alcance: qué absorbe del tablero de Cowork

Equipos decidió que el tablero nuevo **reemplaza al de Cowork para los estudios que corran en INVOKE 2**. No es el alcance acotado que supone el PRD, y la diferencia es deliberada: deja un solo lugar donde mirar un operativo de INVOKE 2 en vez de dos.

Eso cambia el entregable en un punto concreto. Además de los indicadores del discador, el tablero tiene que calcular **productividad por encuestador y contactabilidad por franja desde el log de eventos**, que es lo que hoy el tablero de Cowork obtiene del CDR de uContact.

| Qué | Dónde vive después de este cambio |
| --- | --- |
| Estudios de INVOKE 2 | Tablero propio, único lugar |
| Estudios del sistema anterior | Tablero de Cowork sobre el CDR de uContact, sin cambios |
| Operativos mixtos, con casos en los dos sistemas | Los dos tableros, uno por sistema. No se unifican |

**Este encargo no toca el tablero de Cowork.** Sigue funcionando igual; lo que cambia es que deja de ser la fuente para los estudios de INVOKE 2. Se retira junto con la vista de compatibilidad `invoke.cdr_compat`, el día que no quede ningún estudio en la solución anterior, como ya dice la cabecera de la migración `0008`.

La buena noticia del lado del cálculo es que casi nada hay que inventar. `invoke.productividad(estudio, desde, hasta)` ya devuelve horas de sesión, intentos, contactos, completas, interrumpidas, rechazos, agendadas, completas por hora, cooperación y ocupación, y ya acepta un rango de fechas arbitrario. `invoke.tasa_contacto_observada(estudio, franja, desde)` ya devuelve la contactabilidad por franja. El trabajo está en la agregación por período y en la pantalla, no en las fórmulas.

## Las cuatro vistas

El tablero se mira **en diferido, por operativo**: al cierre del día o al cierre del campo. No compite con la consola de supervisión, que es la que sirve para reaccionar en el momento. De ahí sale una regla de diseño: si un número solo sirve para actuar en los próximos minutos, va en la consola y no acá.

Cada vista es una pestaña de la misma página, con un selector de estudio y un selector de período arriba.

| Vista | Para qué decisión | Roles que la ven |
| --- | --- | --- |
| **Operativo** | ¿El estudio está rindiendo? ¿Hay que cambiar el discado, el horario o la muestra? | administrador |
| **Sala** | ¿Cómo trabajó cada encuestador y quién necesita apoyo? | supervisor, administrador |
| **Muestra y cuotas** | ¿Llegamos al objetivo? ¿Qué cuota se está por llenar y cuál no avanza? | investigador, administrador |
| **Resumen** | ¿Cómo viene la cartera de operativos? | administrador |

### El problema de los roles

Las cuatro audiencias que Equipos nombró — coordinación de campo, supervisión, investigación y dirección — no se corresponden con los cuatro roles que el sistema tiene, que son encuestador, supervisor, administrador e investigador. Coordinación y dirección entran hoy como administrador, y eso le daría a dirección acceso a crear estudios y dar de alta usuarios.

La propuesta es **no agregar roles en este encargo**: las vistas se mapean como dice la tabla y dirección entra como administrador. Si más adelante hace falta dar acceso a alguien que no debe ver el detalle operativo ni los nombres de los encuestadores, se agrega un rol `lectura_direccion` que solo abre la vista Resumen. Queda como decisión abierta más abajo.

El rol **encuestador no accede al tablero**. Ver la productividad comparada de la sala no es parte de su trabajo y expone el rendimiento de sus compañeros.

## Los indicadores y de dónde salen

Todo sale del log de eventos o de funciones que ya existen. La columna de origen es lo que Claude Code tiene que respetar: ningún número se calcula de otra forma que la que ya usó el sistema para mostrarlo en vivo, o las dos pantallas van a discrepar y nadie va a saber cuál creer.

### Vista Operativo

| Indicador | Origen | Nota |
| --- | --- | --- |
| Completas contra objetivo, por día | `invoke.evento` tipo `disposicion_encuesta` código 3 | Serie acumulada contra `estudio.objetivo_completas` |
| Proyección de cierre | Ritmo de los últimos 5 días de campo | Fecha estimada, con la advertencia de que supone ritmo constante |
| Abandono real y reportado, por día y por franja | `invoke.tasa_abandono(estudio, desde, hasta)` | El real incluye falsos positivos de AMD; mostrar los dos juntos |
| N vigente en el tiempo | Eventos `pacer_ajuste`, con `n_anterior`, `n_nuevo` y `motivo` | Escalonado, no interpolado: N cambia de golpe |
| Llamadas descartadas | Eventos `llamada_descartada` | Separadas de los abandonos, siempre |
| Contactabilidad por franja | `invoke.tasa_contacto_observada(estudio, franja, desde)` | Es el insumo que decide en qué horario conviene llamar |
| Reparto de frescos y reintentos | Eventos de entrega de caso | Efectivo contra `estudio.proporcion_frescos` |

### Vista Sala

| Indicador | Origen | Nota |
| --- | --- | --- |
| Productividad por encuestador | `invoke.productividad(estudio, desde, hasta)` | Ya trae horas, intentos, contactos, completas, completas por hora, cooperación y ocupación |
| Calidad de audio agregada | `invoke.calidad_red` | Porcentaje de muestras con pérdida mayor a 3% o jitter mayor a 30 ms, porcentaje por TURN, porcentaje transcodificando |
| Parciales sin promover | Eventos `disposicion_encuesta` código 7 sin promoción posterior | Es una cola de trabajo pendiente del supervisor |
| Casos fuera de marco creados | `invoke.evento` con origen derivado | Por encuestador, con su tasa de conversión a completa |

La cooperación y las completas por hora van **siempre juntas en la misma tabla**, nunca una sola. El documento de fórmulas lo exige y la razón es que cada una por separado empuja a la sala en la dirección equivocada.

### Vista Muestra y cuotas

| Indicador | Origen | Nota |
| --- | --- | --- |
| Avance de cada cuota | `GET /api/estudios/{id}/cuotas` | Logradas sobre objetivo, y logradas fuera de marco aparte |
| Distribución de disposiciones finales | `invoke.clasificar_casos` | La misma que usa la ficha técnica |
| Las cuatro tasas, parciales | `reportes.ficha_tecnica(estudio, 'parcial')` | Con su denominador al lado y la regla de los 30 casos |
| Composición derivada por estrato | `reportes.fuera_de_marco(estudio)` | Con la alerta cuando supera el umbral del estudio |
| Agotamiento del pool | Casos elegibles restantes contra casos sin intentos | Dice si el campo se va a quedar sin muestra antes del objetivo |

### Vista Resumen

Una fila por operativo abierto, sin nombres de encuestadores: estudio, estado, días de campo, completas sobre objetivo, tasa de respuesta parcial, abandono real y fecha estimada de cierre.

## Dónde vive

Una página nueva, `web/tablero.html` con `web/js/tablero.js`, al lado de las cinco que ya existen. Entra por el mismo ingreso y aparece en los accesos laterales según el rol, igual que Sala y Editor.

Los endpoints van bajo el prefijo del estudio, con los roles entre paréntesis:

```
GET /api/estudios/{id}/tablero/operativo?desde=&hasta=   (administrador)
GET /api/estudios/{id}/tablero/sala?desde=&hasta=        (supervisor, administrador)
GET /api/estudios/{id}/tablero/muestra                   (investigador, administrador)
GET /api/tablero/resumen                                 (administrador)
```

### Sin paso de build

La regla 10 de `CLAUDE.md` no admite excepciones: HTML, CSS y JS plano con módulos ES, tipos con JSDoc y `tsc -p .` en CI. Eso deja dos caminos para los gráficos, y la recomendación es el primero:

1. **SVG dibujado a mano**, en un módulo propio. Los tipos de gráfico que el tablero necesita son pocos — línea en el tiempo, barras por franja, escalonado para N — y ninguno es complejo. Sin dependencia nueva que mantener ni vendorear.
2. Vendorear una biblioteca chica en `web/vendor/`, como ya se hizo con SIP.js. Más rápido de escribir, una dependencia más de la que depende una pantalla que nadie mira durante el campo.

El gráfico de N vigente tiene una exigencia propia: es **escalonado**, no interpolado. N no cambia de a poco entre dos ajustes; se queda quieto y salta. Una línea interpolada inventa valores que el discador nunca tuvo.

### Qué no cambia

La consola de supervisión queda igual. El tablero no es una segunda consola y no se actualiza solo: carga al abrirlo y al cambiar el período.

## Datos y desempeño

`invoke.evento` crece rápido: un operativo de 1.500 casos trabajados genera del orden de 10.000 eventos, y las consultas del tablero barren rangos de días enteros agrupando por día y por franja. Hecho sin cuidado, cada carga del tablero es un recorrido completo de la tabla.

La salida es un **rollup diario por estudio y franja**, con las cuentas que las cuatro vistas necesitan: intentos, contactos, completas, abandonadas, descartadas, detecciones de AMD y falsos positivos. Se recalcula para el día en curso cuando alguien abre el tablero, y los días cerrados se escriben una sola vez.

> **El rollup es una proyección, no un hecho.** La regla 2 de `CLAUDE.md` manda: se puede reconstruir entero desde `invoke.evento`, ningún reporte oficial lo lee, y tiene que existir la función que lo reconstruye. Si el rollup y el log discrepan, el log gana.

Eso obliga a una verificación en la suite: para un estudio sembrado, el rollup reconstruido tiene que dar exactamente lo mismo que la consulta directa sobre el log. Es la única forma de que nadie termine discutiendo con dos números distintos del mismo operativo.

### Costo

El tablero **no agrega infraestructura**. Se sirve desde las Cloud Functions y la base que ya están desplegadas, así que el costo incremental es carga de consulta sobre la instancia de Cloud SQL que ya se paga, y el rollup existe justamente para que esa carga no crezca con el tamaño del operativo. No cambia la cuenta mensual de forma medible.

Si en algún momento el tablero se abre a muchos usuarios a la vez, lo primero que hay que mirar es si conviene una réplica de lectura, y eso **sí** tendría costo propio. Hoy no hace falta: son cuatro o cinco personas mirando al cierre del día.

## Decisiones abiertas

Cuatro cosas que Equipos tiene que resolver. Ninguna frena el arranque de la implementación, pero las dos primeras hay que contestarlas antes de cerrar la vista correspondiente.

- [ ] **Acceso de dirección.** ¿Alcanza con que entren como administrador, o hace falta un rol de solo lectura que abra únicamente la vista Resumen? Si se quiere que dirección no vea nombres de encuestadores ni pueda crear estudios, hace falta el rol.
- [ ] **Período por defecto.** ¿El tablero abre en el día en curso, en los últimos 7 días o en el operativo completo desde su activación? Cambia qué consulta se optimiza primero.
- [ ] **Proyección de cierre.** ¿Sobre cuántos días se calcula el ritmo? Cinco días de campo es la propuesta, pero es una convención de investigación, no una decisión técnica.
- [ ] **Exportación del tablero.** ¿Hace falta bajar cada vista a Excel para pegarla en un informe de cliente, o alcanza con mirarla en pantalla? Si hace falta, es trabajo adicional en este mismo encargo.

## Criterios de aceptación

- [ ] Con un estudio sembrado, cada número del tablero coincide **exactamente** con el que devuelve el endpoint de reportes o la consola para el mismo período. Un test lo verifica.
- [ ] El rollup reconstruido desde cero da lo mismo que la consulta directa sobre `invoke.evento`, y existe la función que lo reconstruye.
- [ ] `python scripts/verificar_accesos.py` pasa: el rollup es una proyección y la aplicación no puede escribirla fuera de su función.
- [ ] La vista Operativo muestra abandono real y reportado juntos, y las llamadas descartadas separadas de los abandonos.
- [ ] El gráfico de N vigente es escalonado y cada escalón muestra el motivo del evento `pacer_ajuste` que lo produjo.
- [ ] La vista Sala muestra cooperación y completas por hora en la misma tabla, y aplica la regla de los 30 casos: con menos, «x de y» en lugar de porcentaje.
- [ ] Un encuestador que entra a `/tablero.html` recibe un 403, no una pantalla vacía.
- [ ] Con un operativo de 1.500 casos trabajados y 30 días de campo, cada vista carga en menos de 3 segundos.
- [ ] La suite entera sigue verde: `pytest -q`, `node --test tests/js/*.test.mjs` y `tsc -p .`.
- [ ] `docs/manual.md` suma una sección del tablero en el capítulo del investigador y en el del supervisor.

## Fuera de alcance

- **El tablero de productividad de Cowork.** No se toca. Sigue sirviendo a los estudios del sistema anterior hasta que no quede ninguno.
- **La vista de compatibilidad `invoke.cdr_compat`.** Se retira junto con el tablero viejo, no acá.
- **Tiempo real.** El tablero carga al abrirlo. Lo que hay que ver en el momento vive en la consola de supervisión.
- **Reportes al cliente.** La ficha técnica y la exportación siguen donde están. El tablero es para operar, no para entregar.
- **Alertas y notificaciones.** Nada de avisos automáticos por correo ni por otro canal en este encargo.
- **Comparación entre operativos distintos.** La vista Resumen los lista, no los compara: cada estudio tiene su marco y sus tasas no son comparables entre sí sin cuidado metodológico.
