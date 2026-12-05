# Costos estimados de la infraestructura — INVOKE 2

Dec 5, 2026 · @Equipos

Cuánto cuesta por mes la infraestructura de `invoke-equipos` en Google Cloud y Firebase, **sin Twilio** (el trunk y los minutos de telefonía van aparte). Son estimaciones: la cifra que vale es la de la facturación, y la sección «Cómo medir el costo real» dice cómo leerla.

## Resumen

| Situación | USD por mes |
| --- | --- |
| Todo prendido, sin campo | **~300** (medido: 10 USD en un día) |
| Prendido solo 8 horas los días hábiles (`scripts/infra.sh`) | ~105 |
| Prendido solo 4 horas los días hábiles | ~70 |
| Todo apagado | ~40 |
| Campo real: 30 puestos, 8 horas, 22 días | ~350 a 390 |

Cada hora prendida suma unos **0,36 USD**. Cómo apagar y prender: `docs/apagar-y-prender.md`.

## De dónde salen los números

**El dato real.** Un día completo de diciembre de 2026, con todo prendido y sin campo, la facturación del proyecto marcó **10 USD**, unos 300 USD por mes.

**La primera estimación daba de más.** La estimación anterior, de unos 420 USD por mes de piso (14 USD por día), partía de los precios de lista y de los tamaños de `docs/despliegue.md`. Un 40 % de diferencia con el dato real no se explica por redondeo. Lo más probable:

1. **El recargo de São Paulo.** Los precios de `southamerica-east1` se calcularon con un recargo de 30 a 60 % sobre los de EE. UU. Para Cloud SQL no se encontró la tarifa de São Paulo y se extrapoló desde la de Iowa. Es el componente más grande y el menos seguro.
2. **El nivel gratuito de Cloud Run.** No se descontó. Con facturación por instancia, cada cuenta de facturación tiene por mes 240.000 vCPU-segundos y 450.000 GiB-segundos gratis, unos tres días de una instancia.
3. **`sala` casi sin uso.** Se estimó con puestos conectados. En pruebas, su instancia mínima pasa casi todo el tiempo ociosa, que se cobra mucho menos.
4. **La salida de red.** Se estimó con llamadas. En un día sin campo es casi cero.

**Dos razones por las que el dato real podría quedarse corto.** Conviene descartarlas antes de dar los 300 USD por buenos:

- **Créditos.** Si la cuenta de facturación tiene créditos (de prueba gratuita o promocionales), el informe muestra por defecto el costo **neto** de créditos. En ese caso el costo de verdad es mayor, y la estimación de lista podría estar cerca. En el informe, desmarcá «Créditos» y mirá de nuevo.
- **Atraso de la facturación.** El costo de un día se sigue completando durante uno o dos días. Si el día que se miró era el anterior, puede estar incompleto. Medí un día de hace por lo menos tres.

## Por componente

La columna «Ajustado» baja cada componente en la proporción que separa la estimación de lista del dato real. Los precios fijos conocidos, como las IP, no se tocan. **El reparto es estimado: el total es el único dato medido.** Cuando se mida por SKU, completá la última columna.

| Componente | Cómo está desplegado | De lista | Ajustado (mes) | Ajustado (día) | Real (mes) |
| --- | --- | --- | --- | --- | --- |
| Cloud SQL | db-custom-2-8192 (2 vCPU, 8 GB), Enterprise, sin alta disponibilidad, backup diario y recuperación a un punto en el tiempo | 140–165 | ~100 | ~3,30 | |
| Cloud Run `ari` y `pacer` | Una instancia siempre prendida cada uno, con la CPU siempre asignada (1 vCPU, 512 MB) | ~120 | ~85 | ~2,80 | |
| VM `pbx` | e2-standard-2 y disco de 50 GB | ~85 | ~60 | ~2,00 | |
| VM `turn` | e2-small | ~21 | ~15 | ~0,50 | |
| Conector de VPC | Dos instancias e2-micro siempre prendidas | ~20 | ~15 | ~0,50 | |
| Cloud Run `sala` | Una instancia mínima, ociosa sin puestos | 15–45 | ~10 | ~0,30 | |
| IP públicas fijas | `pbx-ip` y `turn-ip`, en uso | ~7 | ~7 | ~0,25 | |
| Bucket, Functions, imágenes, secretos, Cloud Build | — | 5–15 | ~5 | ~0,15 | |
| Firebase Hosting y Auth | Dentro del nivel gratuito | 0 | 0 | 0 | |
| **Total fijo** | | **~420** | **~300** | **~10** | |

Lo que **varía** con el campo, encima del fijo:

| Qué | Cuánto |
| --- | --- |
| Salida de red | Audio G.711 hacia los puestos y hacia el trunk, unos 40 MB por hora por pata. Con 30 puestos, 8 horas y 22 días, unos 400 GB: 40 a 60 USD por mes |
| `sala` con puestos conectados | 10 a 30 USD por mes más que ociosa |
| Grabaciones | Unos 25 GB por mes a sala llena, **acumulativos**: menos de 1 USD el primer mes y unos 10 al año, mientras no se defina la retención (P-11) |

## Apagado

| Qué sigue cobrando | USD por mes |
| --- | --- |
| Conector de VPC | ~15 |
| Las dos IP fijas: con la VM detenida se cobran a la tarifa de IP sin uso, el doble que en uso | ~15 |
| Discos de las VM | ~8 |
| Almacenamiento y backups de Cloud SQL | ~4 |
| Bucket de grabaciones | ~1 |
| **Total** | **~40** |

Prendido, el costo por hora es (300 − 40) / 730 ≈ **0,36 USD**. De ahí salen los escenarios:

| Escenario | Horas prendido por mes | USD por mes |
| --- | --- | --- |
| Siempre prendido | 730 | ~300 |
| 8 horas, días hábiles | ~176 | 40 + 63 ≈ 105 |
| 4 horas, días hábiles | ~88 | 40 + 32 ≈ 70 |
| 2 días de prueba completos por semana | ~200 | 40 + 72 ≈ 110 |
| Apagado todo el mes | 0 | ~40 |

Cloud Run tarda hasta 15 minutos en cerrar su última instancia después de apagar, y Cloud SQL se cobra mientras arranca. Sumá unos minutos por cada vez que se apaga y se prende.

## Cómo bajarlo, en orden

| # | Qué | Ahorro por mes | Cuándo conviene | Costo de hacerlo |
| --- | --- | --- | --- | --- |
| 1 | Apagar entre pruebas (`docs/apagar-y-prender.md`) | 190 a 230 | Ya, mientras no haya campo | Ninguno: el script ya está |
| 2 | Cloud SQL más chica durante el piloto (1 vCPU, 3,75 GB) | ~55 | Si las pruebas no necesitan 2 vCPU. Antes del campo con 30 puestos, volver a medir | Un reinicio de la base, de unos minutos |
| 3 | Salida directa a la VPC en Cloud Run y Functions, en lugar del conector | ~15, también apagado | Cuando se toque el despliegue por otro motivo | Cambiar 11.2 y 12.3 de `docs/despliegue.md` y redesplegar |
| 4 | Retención de grabaciones (P-11) | Crece con el tiempo | Antes del primer campo largo | Una regla de ciclo de vida en el bucket |
| 5 | Descuentos por compromiso de uso (Cloud SQL y VM, 1 o 3 años) | 25 a 55 % de lo comprometido | **Solo con todo prendido de forma estable**, en producción | Se paga aunque esté apagado: no combina con el punto 1 |

## Cómo medir el costo real

**Dónde:** consola de Google Cloud, con una cuenta que vea la facturación.

1. **Facturación → Informes.**
2. Filtrá por el proyecto `invoke-equipos`.
3. Elegí un rango de días completos, terminado hace por lo menos tres días.
4. **Agrupar por: SKU.** Cada fila es una parte de un componente de la tabla de arriba: Cloud SQL, por ejemplo, aparece separado en vCPU, memoria y almacenamiento.
5. Mirá el costo con y sin «Créditos» marcado.

Con eso se completa la columna «Real» y se corrigen las estimaciones. Para más detalle, la exportación de la facturación a BigQuery da el costo por hora y por SKU.

**Alerta de presupuesto.** En **Facturación → Presupuestos y alertas**, creá un presupuesto para el proyecto con avisos al 50, 90 y 100 %:

- 150 USD por mes mientras se apaga entre pruebas;
- 350 USD por mes cuando quede siempre prendido.

Si llega un aviso antes de lo esperado, lo más probable es que haya quedado algo prendido: `bash scripts/infra.sh estado`.

## Registro de mediciones

| Fecha | Estado | Costo | Nota |
| --- | --- | --- | --- |
| Diciembre de 2026, un día completo | Todo prendido, sin campo | 10 USD | Dato informado. Falta confirmar si es neto de créditos |
