# Apagar y prender la infraestructura — INVOKE 2

Dec 5, 2026 · @Equipos

Instrucciones paso a paso para apagar la infraestructura de `invoke-equipos` cuando no hay campo ni pruebas, y volver a prenderla. Apagada cuesta unos 40 USD por mes en lugar de unos 300; el detalle está en `docs/costos.md`.

**Cómo leer cada paso.** Igual que en `docs/despliegue.md`: cada paso dice **dónde** se ejecuta, trae los comandos para copiar y pegar, y termina con un **Comprobá**. Si una comprobación falla, no sigas: «Si algo falla» dice qué mirar.

## Qué se apaga y qué no

| Qué | Apagado | Sigue cobrando |
| --- | --- | --- |
| Cloud Run `ari`, `pacer` y `sala` | Sin instancias mínimas: Cloud Run cierra la última en unos 15 minutos | Nada |
| VM `pbx` y `turn` | Detenidas | Los discos y las dos IP públicas fijas |
| Cloud SQL | Detenida | El almacenamiento y los backups |
| Conector de VPC | No se apaga: solo se puede borrar | Sus dos instancias |
| Functions, Hosting, Auth | No se tocan: no tienen costo fijo | — |
| Bucket de grabaciones | No se toca | El almacenamiento |

Nada se borra. Los datos de la base, las grabaciones, los discos y las IP públicas quedan como estaban, así que al prender no hay que tocar el DNS, `web/js/config.js` ni ningún secreto.

Con todo apagado, la web abre pero no puede iniciar sesión en la sala ni cargar datos. Es lo esperado.

## Cuándo y cuánto tarda

| Qué | Corta llamadas | Tiempo |
| --- | --- | --- |
| Apagar | **Sí**, pero el script se niega si hay llamadas por el trunk. Hacelo sin encuestadores conectados | 5 minutos, casi todo en Cloud SQL |
| Prender | — | 5 minutos, más uno o dos hasta que Asterisk termina de arrancar |

**Prendé por lo menos 15 minutos antes** de que entren los encuestadores.

**No apagues ni prendas alrededor de las 4:00 de Uruguay (7:00 UTC).** A esa hora corre el backup diario de Cloud SQL, y mientras dura no acepta el cambio.

## Antes de empezar

**Qué necesitás:**

- Tu máquina con `gcloud`, sesión iniciada (`gcloud auth login`) y el archivo `~/invoke-despliegue.env`.
- El repositorio en una versión que tenga `scripts/infra.sh` (`git pull origin main`).
- Permiso para entrar a la VM `pbx` por IAP: es el mismo `gcloud compute ssh pbx` de `docs/despliegue.md`. El script lo usa para preguntar si hay llamadas en curso.

**Dónde:** tu máquina, en la raíz del repositorio. Todos los pasos de este documento se ejecutan ahí.

```bash
source ~/invoke-despliegue.env
gcloud config set project $PROYECTO
```

**Comprobá:** `echo $PROYECTO $REGION $ZONA` muestra `invoke-equipos southamerica-east1 southamerica-east1-a`.

## Apagar

### 1. Ver el estado

```bash
bash scripts/infra.sh estado
```

**Comprobá:** muestra una línea por componente:

```text
Proyecto: invoke-equipos
  base     ALWAYS	RUNNABLE
  pbx      RUNNING
  turn     RUNNING
  pacer    instancias mínimas: 1
  sala     instancias mínimas: 1
  ari      instancias mínimas: 1
```

Si ya dice `NEVER`, `TERMINATED` y `0`, está apagado y no hay nada que hacer.

### 2. Confirmar que no hay nadie trabajando

En la consola de supervisión, ningún encuestador conectado ni llamadas en curso. El script revisa el trunk, pero no puede saber si alguien está por entrar.

### 3. Apagar

```bash
bash scripts/infra.sh apagar
```

El script hace esto, en este orden:

1. Le pregunta al PBX si hay llamadas por el trunk. Si hay alguna, se niega y no toca nada.
2. Muestra `Apagar INVOKE 2 (…) en: invoke-equipos` y pregunta `¿Seguro? [s/N]`. Respondé `s`.
3. Deja `pacer` y `sala` sin instancias mínimas.
4. Espera 20 segundos y recién después hace lo mismo con `ari`. Así `ari` alcanza a consumir lo último que encoló `pacer`: un comando pendiente no vence, y si quedara en la cola se discaría al prender (P-18 de `docs/decisiones.md`).
5. Detiene las VM `pbx` y `turn`.
6. Detiene Cloud SQL. Es lo que más tarda.

**Comprobá:** termina con `Apagado.` y el estado final muestra:

```text
  base     NEVER	…
  pbx      TERMINATED
  turn     TERMINATED
  pacer    instancias mínimas: 0
  sala     instancias mínimas: 0
  ari      instancias mínimas: 0
```

La última instancia de cada servicio de Cloud Run tarda hasta 15 minutos en cerrarse. No hace falta esperarla.

## Prender

### 1. Prender

```bash
bash scripts/infra.sh prender
```

El script hace esto, en este orden:

1. Pregunta `¿Seguro? [s/N]`. Respondé `s`.
2. Prende Cloud SQL y espera a que esté lista.
3. Prende las VM `pbx` y `turn`. Asterisk (`invoke-pbx`), el proxy de la base (`invoke-sqlproxy`) y coturn arrancan solos.
4. Deja `ari`, `sala` y `pacer` con una instancia mínima.

**Comprobá:** termina con `Prendido.` y el estado muestra `ALWAYS`, `RUNNING` y `1`.

### 2. Comprobar que `ari` llegó a Asterisk

Esperá uno o dos minutos: Asterisk tarda en arrancar y `ari` reintenta solo hasta conectarse.

```bash
gcloud run services logs read ari --region=$REGION --limit=20
```

**Comprobá:** entre las últimas líneas aparece `conectado a ARI`. Si en cambio se repiten errores de conexión durante más de cinco minutos, mirá «Si algo falla».

### 3. Prueba corta

1. Entrá a `https://invoke-equipos.web.app` con un usuario encuestador.
2. Abrí el puesto.

**Comprobá:** la tarjeta del puesto dice que el audio está conectado. Si el navegador había quedado abierto desde antes de apagar, recargá la página.

## Si algo falla

| Qué ves | Qué pasa | Qué hacer |
| --- | --- | --- |
| `falta PROYECTO` (o `REGION`, `ZONA`) | No cargaste el archivo de valores | `source ~/invoke-despliegue.env` |
| `gcloud apunta a 'otro-proyecto'` | `gcloud` está configurado en otro proyecto | `gcloud config set project $PROYECTO` |
| `hay N llamada(s) por el trunk` | Hay llamadas en curso | Esperá a que terminen y volvé a correr `apagar`. Para verlas: `gcloud compute ssh pbx --zone=$ZONA --tunnel-through-iap --command='sudo docker exec invoke-pbx asterisk -rx "core show channels"'` |
| `no pude preguntarle al PBX` | Falló el `ssh` por IAP: sesión de `gcloud` vencida, falta el permiso de IAP o la VM no responde | Probá `gcloud compute ssh pbx --zone=$ZONA --tunnel-through-iap` a mano. Si la VM no responde y estás seguro de que no hay llamadas, usá «Sin el script» |
| Cloud SQL responde que hay otra operación en curso | Un backup u otro cambio en marcha | Esperá unos minutos y volvé a correr el mismo comando |
| El script se cortó a la mitad (Ctrl-C, se cayó la red) | Quedó medio apagado o medio prendido | Volvé a correr el mismo comando. Lo que ya estaba hecho se pide de nuevo y queda igual; si `gcloud` avisa que no hay nada que cambiar, seguí |
| Después de prender, `ari` no dice `conectado a ARI` | Asterisk no arrancó, o no llega a la base | En la VM `pbx`: `sudo systemctl status invoke-sqlproxy invoke-pbx` y `sudo journalctl -u invoke-pbx -n 50 --no-pager`. Si el proxy falla, la base todavía no está lista: esperá y reiniciá con `sudo systemctl restart invoke-sqlproxy invoke-pbx` |
| La web abre pero no inicia sesión | Algo sigue apagado o arrancando | `bash scripts/infra.sh estado`, y esperá un par de minutos después de prender |
| El puesto conecta pero no tiene audio | El navegador quedó con la conexión de antes | Recargá la página. Si sigue, revisá TURN: `gcloud compute ssh turn --zone=$ZONA --tunnel-through-iap --command='sudo docker ps'` muestra el contenedor `turn` |

## Sin el script

Si `scripts/infra.sh` no está disponible, o la VM `pbx` no responde, estos son los mismos pasos a mano. Respetá el orden.

**Apagar.** Primero mirá que no haya llamadas, como en «Si algo falla».

```bash
gcloud run services update pacer --region=$REGION --min-instances=0 --quiet
gcloud run services update sala --region=$REGION --min-instances=0 --quiet
sleep 20
gcloud run services update ari --region=$REGION --min-instances=0 --quiet
gcloud compute instances stop pbx turn --zone=$ZONA --quiet
gcloud sql instances patch invoke --activation-policy=NEVER --quiet
```

**Prender:**

```bash
gcloud sql instances patch invoke --activation-policy=ALWAYS --quiet
gcloud compute instances start pbx turn --zone=$ZONA --quiet
gcloud run services update ari --region=$REGION --min-instances=1 --quiet
gcloud run services update sala --region=$REGION --min-instances=1 --quiet
gcloud run services update pacer --region=$REGION --min-instances=1 --quiet
```

Después de prender, hacé los pasos 2 y 3 de «Prender».
