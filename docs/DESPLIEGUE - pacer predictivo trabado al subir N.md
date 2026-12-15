# Desplegar la corrección del predictivo trabado al subir N — INVOKE 2

Dec 15, 2026 · @Equipos

Esta guía lleva el entorno ya desplegado (`invoke-equipos`) a la versión con la corrección del lazo del predictivo (DI-135). Los pasos se siguen en orden.

**El defecto.** El `pacer` guardaba un N nuevo solo si cambiaba al menos 0,05, y lo comparaba en coma flotante: `1,15 − 1,10` da `0,0499…`. Pasaba en dos de cada tres valores, así que el lazo calculaba la subida pero no la guardaba, y en el ciclo siguiente volvía a partir del N viejo. Por ejemplo, después de un episodio de abandono alto que lo bajó a 1,00, el predictivo subía hasta 1,10 y se quedaba ahí. Hasta ahora, la única salida era subirlo a mano con **Fijar N**. Bajar no tenía el problema.

Para un despliegue nuevo, de cero, no hace falta esta guía: `docs/despliegue.md` ya incluye todo.

**Cómo leer cada paso.** Igual que en `docs/despliegue.md`, cada paso dice **dónde** se ejecuta, trae los comandos para copiar y pegar y termina con un **Comprobá**. Si una comprobación falla, no sigas. «Si algo falla» dice qué mirar y «Volver atrás» cómo deshacer.

## Qué cambia

| Dónde | Qué |
| --- | --- |
| Cloud Run | La imagen del servicio `pacer`. El cambio de N se compara en centésimas, como lo guarda la base (`estudio.n_vigente`). También se guarda un cambio menor a 0,05 cuando N llega a un extremo (1 o N máximo) |

No cambian la base, Functions, Hosting, el PBX ni los servicios `ari` y `sala`. Tampoco el trabajo `descargas`. No hay migración.

## Cuándo y cuánto tarda

| Parte | Qué | Corta llamadas | Tiempo |
| --- | --- | --- | --- |
| A | Tu máquina: la versión nueva y la imagen | No | 15 minutos (la construcción) |
| B | Ver cómo están los estudios en predictivo | No | 5 minutos |
| C | Cambiar la imagen del `pacer` | No. Mientras cambia la revisión (unos segundos), el discador no origina llamadas nuevas: las que están en curso siguen | 5 minutos |
| D | Comprobar | — | Lo que tarde un estudio en predictivo en tener ocio |

**Se puede hacer en horario de sala.** El `pacer` no guarda nada en memoria que importe. Lo único que se pierde al reiniciar es la marca de «el último ajuste fue hace menos de un minuto», así que el primer ajuste después del cambio puede llegar antes de lo habitual.

## Antes de empezar

**Qué necesitás:**

- Tu máquina con `gcloud` y el archivo `~/invoke-despliegue.env`, como en las guías anteriores.
- La versión a instalar. Es el commit del merge de este cambio en `main`, o cualquier etiqueta o commit posterior. Abajo se llama `VERSION`.
- Para B y D, una sesión en la VM `pbx` con `ADMIN_DSN`, como en el paso B2 de las guías anteriores.

**Shell.** Si tu terminal es zsh (macOS), corré esto primero en cada terminal nueva:

```bash
setopt interactivecomments
```

---

## Parte A — Tu máquina

### A1. Traer la versión nueva

**Dónde:** tu máquina, en la raíz del repositorio.

```bash
git fetch
git checkout VERSION
git status --short
grep -c cambio_significativo invoke/dominio/pacer.py services/pacer/main.py
```

**Comprobá:** `git status` no muestra cambios, y el `grep` da un número mayor que `0` para cada uno de los dos archivos.

### A2. La imagen

`cloudbuild.yaml` construye las cuatro imágenes con el commit como etiqueta. Solo se usa la de `pacer`.

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
gcloud builds submit --config infra/cloudrun/cloudbuild.yaml \
  --substitutions=_REGION=$REGION,_ETIQUETA=$ETIQUETA .
gcloud artifacts docker images list $REGION-docker.pkg.dev/$PROYECTO/invoke/pacer --include-tags --format='value(tags)'
```

**Comprobá:** `gcloud builds submit` termina en `SUCCESS`, y la última línea incluye `$ETIQUETA`.

---

## Parte B — Cómo están los estudios en predictivo

**Dónde:** la VM `pbx`, con `ADMIN_DSN`.

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT codigo, estado, n_inicial, n_vigente, n_maximo FROM invoke.estudio WHERE modo_discado = 'predictivo' AND ajuste_automatico ORDER BY codigo" | tee ~/predictivo-antes-di135.txt
```

**Comprobá:** imprime una línea `codigo|estado|n_inicial|n_vigente|n_maximo` por estudio en predictivo con ajuste automático, o nada si no hay ninguno. Si no hay ninguno, el defecto no afectaba a nadie: desplegá igual (C) y la prueba D queda para cuando haya uno.

Un `n_vigente` clavado en 1,10, 1,35, 1,60… (justo debajo de un valor donde la subida fallaba), con la sala esperando, es la marca del defecto. Si un supervisor lo subió a mano con **Fijar N**, puede estar en cualquier valor.

---

## Parte C — Cambiar la imagen del `pacer`

**Dónde:** tu máquina, en la raíz del repositorio, en la versión de A1.

`gcloud run services update` cambia la imagen y conserva cuenta, red, secretos, variables y la instancia única. La revisión actual queda anotada para «Volver atrás».

```bash
source ~/invoke-despliegue.env
ETIQUETA=$(git rev-parse --short HEAD)
gcloud run services describe pacer --region=$REGION --format='value(status.latestReadyRevisionName)' | tee ~/pacer-antes-di135.txt
gcloud run services update pacer --region=$REGION --image=$REGION-docker.pkg.dev/$PROYECTO/invoke/pacer:$ETIQUETA
gcloud run services describe pacer --region=$REGION --format='value(spec.template.metadata.annotations."autoscaling.knative.dev/maxScale")'
gcloud run services logs read pacer --region=$REGION --limit=30
```

**Comprobá:**

- `~/pacer-antes-di135.txt` tiene una línea, la revisión anterior.
- El `update` termina sirviendo el 100 % del tráfico.
- La línea siguiente dice `1`: sigue siendo una sola instancia. Dos instancias originarían cada llamada dos veces.
- Los logs no muestran errores de conexión a la base ni excepciones de `ciclo_estudio`.

---

## Parte D — Comprobar

**Dónde:** la VM `pbx`, con `ADMIN_DSN`.

La subida se ve cuando un estudio en predictivo tiene ocio: al menos `min_agentes_predictivo` encuestadores disponibles, esperando en promedio más de 15 segundos, y el abandono de la ventana por debajo del objetivo. En ese caso, `n_vigente` sube 0,05 por minuto.

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT e.codigo, v.ocurrido_en, v.datos ->> 'n_anterior', v.datos ->> 'n_nuevo', v.datos ->> 'motivo' FROM invoke.evento v JOIN invoke.estudio e ON e.id = v.estudio_id WHERE v.tipo = 'pacer_ajuste' AND v.ocurrido_en > now() - interval '30 minutes' ORDER BY v.id DESC LIMIT 20"
```

**Comprobá:** con un estudio en predictivo y ocio, aparecen ajustes «sube R» seguidos, uno por minuto como mucho: por ejemplo, `1.10 → 1.15`, `1.15 → 1.2`, `1.2 → 1.25`. Antes de la corrección, un ajuste `1.10 → 1.15` no aparecía nunca.

Si no hay ningún estudio en predictivo trabajando, no hay nada que ver todavía: la corrección está probada con los tests de `tests/test_pacer.py` (cada escalón de la grilla de 0,05, y el lazo de punta a punta desde cualquier N) y `tests/test_discado.py` (el ciclo contra la base).

---

## Si algo falla

| Síntoma | Qué mirar |
| --- | --- |
| A1: el `grep` da `0` | `VERSION` no trae la corrección: usá el commit del merge o uno posterior |
| C: los logs muestran excepciones | Pasale el log a desarrollo y volvé atrás (abajo). El discador anterior sigue andando, con el defecto |
| C: la instancia máxima no es `1` | Alguien la cambió a mano: `gcloud run services update pacer --region=$REGION --max-instances=1` |
| D: con ocio y sin abandono, N no sube | Mirá el `motivo` de los últimos `pacer_ajuste`: «mantiene R (ventana sin conexiones suficientes)» quiere decir que la ventana tiene menos de 20 conexiones, y «cae a power» que hay menos disponibles que `min_agentes_predictivo`. Ninguno de los dos es el defecto |
| D: N sube de a más de 0,05, o más de una vez por minuto | No debería pasar: pasale los `pacer_ajuste` a desarrollo |

## Volver atrás

En tu máquina:

```bash
source ~/invoke-despliegue.env
gcloud run services update-traffic pacer --region=$REGION --to-revisions=$(cat ~/pacer-antes-di135.txt)=100
```

**Comprobá:** el tráfico queda 100 % en la revisión anotada. El discador vuelve a trabarse al subir, así que, después de un episodio de abandono alto, el supervisor vuelve a subir N a mano con **Fijar N**. No queda nada que limpiar en la base: los `pacer_ajuste` que se escribieron son hechos válidos.
