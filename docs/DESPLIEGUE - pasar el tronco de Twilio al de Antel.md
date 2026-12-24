# INVOKE 2 — Pasar del tronco de Twilio al de Antel sobre el SBC de Isbel

Actualizado Dec 23, 2026 · @Equipos

Guía paso a paso para mover la salida telefónica de INVOKE 2 del tronco SIP de Twilio al de Antel, hospedado en el SBC de Isbel. **Revisada el 23 de diciembre contra el repositorio** (`main` en `9e5906f`, migración `0041`) **y contra las respuestas de Isbel**: cada comando, nombre de regla y variable sale de ahí.

## Qué cambia y qué no

### Lo que se toca

| Dónde | Qué | Cuándo |
| --- | --- | --- |
| `/etc/invoke/pbx.conf` en la VM `pbx` | `TRUNK_HOST`, `TRUNK_IP` y `TRUNK_DOMINIO` pasan a la IP del SBC | En el corte (B3) |
| Plantillas de discado (`invoke.tipo_numero`) | Celular, fijo, gratuito, tarifado e internacionales | En el corte (C2) |
| Servicio `ari` de Cloud Run | `INVOKE_CALLER_ID` pasa a `20999316` | En el corte (B5) |
| `~/invoke-despliegue.env` en la Mac | Los mismos valores, para que un despliegue futuro no vuelva a Twilio | En el corte (B5) |
| Firewall de GCP | Una regla nueva para el SBC en UDP 5060; la de Twilio (`invoke-pbx-sip`) se borra un día después | A1 y E1 |
| Cuenta de Twilio | Se deshabilita el tronco y se borran sus credenciales | Una semana después (E2) |

### Lo que no se toca

- **Ninguna migración.** El esquema no cambia: las plantillas son datos.
- **`infra/asterisk/pjsip.conf`.** El tronco ya es una plantilla con variables. El `outbound_auth` puede quedar: Asterisk solo lo usa cuando el otro lado pide credenciales, y el SBC no las pide.
- **`TRUNK_USUARIO` y el secreto `TRUNK_CLAVE`.** Quedan como están. Con Antel no se usan, pero `cargar_entorno.sh` los exige para arrancar el PBX: si `TRUNK_CLAVE` no se puede leer o está vacío, el PBX no levanta.
- **La regla de firewall `invoke-pbx-medios`** (TCP 8089 y UDP 10000–20000 desde cualquier origen). Es la de los navegadores de los puestos y del TURN, y por ella entra también el audio del SBC. Si se toca, los puestos se quedan sin audio.
- **`sala`, `pacer` y `descargas`.** De Cloud Run solo cambia `ari`, y solo una variable.
- **Los puestos y los códecs.** G.711 alaw de punta a punta, que es lo que pide Antel, ya es lo que hace INVOKE desde C63.
- **Los costos de GCP.** La IP del PBX ya es estática y no se agrega infraestructura.

### Las tres cosas que deciden si sale bien

- **El formato de número.** Antel lo quiere como se marca en Uruguay, e INVOKE guarda los números sin el cero de adelante. Si se cambia el tronco y no las plantillas, no sale ninguna llamada (Parte C).
- **La autenticación es por IP.** El SBC deja pasar lo que viene de nuestra IP pública. Isbel tiene que tenerla cargada (Parte 0).
- **El identificador de llamante.** Antel valida que el `From` sea `20999316`, y con cualquier otro rechaza la llamada. Vive en `INVOKE_CALLER_ID` del servicio `ari`, no en Asterisk (B5).

## Parte 0 — Lo que contestó Isbel

Isbel respondió el 22 de diciembre y la parte técnica quedó cerrada.

### Las respuestas

| Tema | Respuesta |
| --- | --- |
| IP del SBC | `200.125.27.241`, UDP 5060. También hay TCP 5060 y TLS 5061, pero se sigue con UDP |
| Origen de la señalización | La misma IP |
| Origen de los medios | La misma IP, desde sus puertos UDP 6000 a 13999 |
| OPTIONS | El SBC responde los nuestros y manda los suyos: Asterisk tiene que contestarlos |
| Autenticación | Por IP de origen. Sin usuario, sin contraseña y sin REGISTER |
| Host de `From`, `To` y Request-URI | Puede ser la IP del SBC |
| Formato del destino | Nacional, como se marca: `099123456` para celulares, 8 dígitos para fijos |
| Número habilitado para el `From` | `20999316`, en formato nacional |
| Quién valida el `From` | Antel. El SBC no modifica `From` ni PAI |
| Códecs | El SBC no transcodifica: G.711 alaw de punta a punta |
| DTMF | RFC 2833, pasa tal cual |
| Códigos SIP | Los genera Antel y el SBC los pasa sin cambios |
| Canales simultáneos | 30 |
| Llamadas al exterior | `00` + código de país + número, «en principio» |
| Facturación | Por minuto |

### Los valores de configuración

| Variable | Valor | Qué hace | Dónde |
| --- | --- | --- | --- |
| `TRUNK_HOST` | `200.125.27.241` | A dónde van los INVITE y los OPTIONS (`contact` del tronco) | `/etc/invoke/pbx.conf` en la VM y `~/invoke-despliegue.env` en la Mac |
| `TRUNK_IP` | `200.125.27.241` | De dónde acepta Asterisk señalización del tronco (`match` del `identify`) | Los mismos dos |
| `TRUNK_DOMINIO` | `200.125.27.241` | El host del `From` (`from_domain`) | Los mismos dos |
| `INVOKE_CALLER_ID` | `20999316` | El usuario del `From`: lo manda `ari` en cada llamada | Servicio `ari` de Cloud Run y `~/invoke-despliegue.env` |
| `TRUNK_USUARIO` y `TRUNK_CLAVE` | Sin cambios | Nada con Antel, pero el PBX los exige para arrancar | — |

### Antes de empezar: nuestra IP tiene que estar cargada en el SBC

Con autenticación por IP, lo único que nos identifica ante el SBC es la IP pública del PBX. **Confirmá con Isbel que la tiene dada de alta.** Si no, todas las llamadas vuelven con `403` y parece un error de configuración nuestro.

**Dónde:** la Mac.

```bash
source ~/invoke-despliegue.env
gcloud compute addresses describe pbx-ip --region=$REGION --format='value(address,status,users)'
```

**Comprobá:** devuelve una IP, `IN_USE` y una dirección que termina en `/instances/pbx`. Esa IP es `$PBX_IP_PUBLICA`, y es la que tiene que tener Isbel.

La IP **ya es estática**: se reservó como `pbx-ip` en la instalación (`docs/despliegue.md`, paso 2) y la VM se creó con ella. No cambia al apagar la VM, así que el apagado programado no la afecta, y no hay nada que reservar ni costo nuevo. Lo único a recordar: si algún día se recrea la VM, va con `address=pbx-ip`. Con otra IP, el tronco deja de andar entero y sin aviso.

### Las llamadas al exterior

C64 cargó en la `0033` unos doscientos tipos internacionales, uno por país, con la plantilla `PJSIP/+{numero}@trunk`, que es el formato E.164 que pide Twilio. El `{numero}` de esos tipos ya es código de país más número, sin el `+` (el patrón de Venezuela es `^58[0-9]{10}$`), así que con Antel la plantilla pasa a **`PJSIP/00{numero}@trunk`**. Va en C2, con las demás.

Isbel dijo «en principio»: se prueba con una llamada real antes de darlo por bueno (A4).

Dos resguardos que ya vienen puestos:

- **Ningún estudio tiene habilitado un tipo internacional.** C64 los cargó con `predeterminado = false`, y la base se niega a discar un tipo que el estudio no habilitó. Para llamar a un país, un administrador tiene que habilitarlo en ese estudio.
- **Llevan `pacer = false`.** El discador automático no los marca nunca; solo el encuestador, a mano.

## Seguridad al autenticar por IP

Con Twilio, lo que autenticaba era un usuario y una clave. Con Antel es la IP: el SBC deja pasar todo lo que salga de nuestro PBX. La pregunta de seguridad pasa a ser **quién puede hacer que nuestro PBX origine una llamada**. Esto es lo que hay, verificado en el repositorio:

| Capa | Qué hace | Dónde está |
| --- | --- | --- |
| Firewall, señalización | UDP 5060 entra solo desde la IP del proveedor | Regla `invoke-pbx-sip` (`docs/despliegue.md`, paso 2) |
| Asterisk | No hay endpoint anónimo: un INVITE que no viene de la IP del tronco ni se autentica como puesto se rechaza | `pjsip.conf`, `[global]` y `[trunk-identify]` |
| Entrantes | Toda llamada que entra por el tronco se corta | `extensions.conf`, `[invoke-entrante]` |
| Puestos | Un navegador solo puede entrar a su propia sala: no puede marcar un número afuera | `extensions.conf`, `[invoke-puesto]` |
| ARI | Escucha solo en la IP privada, y el firewall solo deja entrar desde el conector de la VPC | `http.conf` y regla `invoke-ari` |
| La base | Antes de cada llamada controla números prohibidos, tipo habilitado para el estudio y permiso del pacer | `tg_evento_validar_discado` (`0021` y `0033`) |
| SSH | Solo por IAP | Regla `invoke-ssh-iap` |

O sea: **las únicas llamadas que salen son las que origina `ari`, y `ari` solo origina lo que la base validó.** Eso no cambia con Antel. Lo que sí hay que hacer:

1. **Cambiar el origen de la regla de señalización**, de Twilio al SBC (A1 y E1).
2. **Cerrar Twilio** cuando Antel esté estable: sus credenciales siguen sirviendo para originar llamadas facturadas a Equipos (E2).
3. **Completar la lista de números que nunca se discan** antes del corte (C3).
4. **Mirar**, porque todo lo de la tabla previene y nada avisa (E3).

### El audio no necesita regla nueva

La regla `invoke-pbx-medios` ya deja entrar UDP 10000–20000 desde cualquier origen, porque la necesitan los navegadores y el TURN. Ese es el rango de RTP de Asterisk (`rtpstart` y `rtpend` en `infra/asterisk/rtp.conf`), y es adonde llega el audio del SBC.

Los puertos 6000–13999 que dio Isbel son **los del SBC**, de donde sale el audio. Una regla de entrada filtra por puerto de destino, así que ese rango no va en ninguna regla nuestra.

### El techo de 30 canales

El tronco tiene 30 canales simultáneos. El pacer apunta a `agentes_disponibles × N`, con `n_maximo` en 3,0 por omisión: con diez encuestadores en predictivo ya puede pedir 30, y hoy no hay ningún tope de llamadas en curso. Si se pasa, Antel rechaza por falta de circuitos, y esos rechazos entran al diccionario como si fueran resultados de la llamada.

Para el piloto, con menos gente, no molesta. Si se crece, lo barato es bajar `n_maximo` a 2,0 en los estudios: con 15 encuestadores queda justo en 30. El tope de verdad está especificado como **C90** (tope global de llamadas simultáneas) y todavía no está implementado.

## Parte A — Probar antes del corte, sin cortar el servicio

Se trabaja sobre el PBX de producción, pero sin cambiar el tronco: se agrega un tronco de prueba al lado del de Twilio, y la sala sigue saliendo por Twilio. Se puede hacer en horario de sala.

### A1. Dejar entrar la señalización del SBC

**Dónde:** la Mac.

Se agrega una regla para el SBC sin sacar la de Twilio: los dos troncos conviven hasta E1.

```bash
source ~/invoke-despliegue.env
gcloud compute firewall-rules create invoke-pbx-sip-antel --network=invoke-vpc --target-tags=pbx \
  --source-ranges=200.125.27.241 --allow=udp:5060
gcloud compute firewall-rules list --filter='name~invoke-pbx' \
  --format='table(name,sourceRanges.list(),allowed[].map().firewall_rule().list())'
```

**Comprobá:** aparecen tres reglas: `invoke-pbx-sip` (UDP 5060 desde la IP de Twilio), `invoke-pbx-sip-antel` (UDP 5060 desde `200.125.27.241`) e `invoke-pbx-medios` (TCP 8089 y UDP 10000–20000 desde `0.0.0.0/0`). Esta última no se toca.

### A2. Entrar a la VM

**Dónde:** la Mac.

```bash
source ~/invoke-despliegue.env
gcloud compute ssh pbx --zone=$ZONA --tunnel-through-iap
```

Lo que sigue en la Parte A corre en la VM `pbx`, en esa sesión.

### A3. Un tronco de prueba al lado del de Twilio

**Dónde:** la VM `pbx`.

Asterisk puede tener dos troncos a la vez. Se agrega un endpoint `antel` sin tocar el `trunk`. Va a mano dentro del contenedor y no en el repositorio: el servicio borra y recrea el contenedor en cada arranque, así que el tronco de prueba desaparece solo en el próximo reinicio, que es lo que se quiere.

```bash
sudo docker exec -i invoke-pbx tee -a /etc/asterisk/pjsip.conf >/dev/null <<'EOF'

[antel]
type=endpoint
transport=transport-udp
context=invoke-entrante
disallow=all
allow=alaw,ulaw
aors=antel
direct_media=no
rtp_symmetric=yes
force_rport=yes
from_domain=200.125.27.241
from_user=20999316

[antel]
type=aor
contact=sip:200.125.27.241
qualify_frequency=30

[antel-identify]
type=identify
endpoint=antel
match=200.125.27.241
EOF
sudo docker exec invoke-pbx asterisk -rx "pjsip reload"
sleep 35
sudo docker exec invoke-pbx asterisk -rx "pjsip show aor antel"
```

El `from_user=20999316` es lo que hace pasar la prueba: Antel valida el `From`, y hoy `ari` manda el identificador de Twilio. El tronco de prueba lo fuerza. En producción no hace falta, porque en el corte cambia `INVOKE_CALLER_ID` (B5).

**Comprobá:** el contacto `sip:200.125.27.241` figura **Avail**: el SBC contestó el OPTIONS. Si queda `Unavail`, revisá A1 y que Isbel haya cargado nuestra IP.

### A4. La primera llamada, desde la consola

**Dónde:** la VM `pbx`.

Con tu celular en formato nacional, con el cero (`099XXXXXX`). La aplicación `Echo` te devuelve tu propia voz: si te escuchás, el audio anda en los dos sentidos.

```bash
sudo docker exec invoke-pbx asterisk -rx "pjsip set logger on"
sudo docker exec invoke-pbx asterisk -rx "channel originate PJSIP/099XXXXXX@antel application Echo"
```

Atendé, hablá, escuchate y cortá. Después:

```bash
sudo docker logs --since 3m invoke-pbx 2>&1 | grep -E "^SIP/2.0 [0-9]{3}|^INVITE sip:" | head -20
sudo docker exec invoke-pbx asterisk -rx "pjsip set logger off"
```

**Comprobá:** en orden, `100 Trying`, después `180 Ringing` o `183 Session Progress` (sonó el celular) y, al atender, `200 OK`.

Si no:

- **`403`:** el SBC no reconoce nuestra IP, o Antel no acepta el `From`. Confirmá con Isbel las dos cosas.
- **`404` o `484`:** el número no está en el formato que espera: va con el cero y nueve dígitos.
- **`401` o `407`:** el SBC pide credenciales. No debería, porque autentica por IP: consultalo con Isbel antes de seguir.
- **Atienden y no te escuchás:** es RTP. Revisá que `invoke-pbx-medios` exista y que el transporte anuncie nuestra IP pública: `sudo docker exec invoke-pbx asterisk -rx "pjsip show transport transport-udp"` tiene que mostrar `external_media_address` con esa IP.
- **Atienden y nunca llega el `200 OK`:** es la falla de supervisión de atención que ya se vio con Twilio. Si pasa también con Antel, el problema está en la red del operador: va a Isbel con la hora y el número.

Repetí con un fijo (`PJSIP/2XXXXXXX@antel`, ocho dígitos) y, si se van a usar, con un número del exterior (`PJSIP/00` + país + número `@antel`).

### A5. La misma prueba, pasando por INVOKE

**Dónde:** el navegador, como administrador.

A4 prueba el tronco. Esto prueba además la plantilla y el camino de `ari`, que es por donde van a salir las llamadas de la sala. El diálogo **Probar** de Telefonía tiene su propio campo de plantilla, que no se guarda: no hay riesgo de cambiar nada.

1. En **Administración → Telefonía**, en la fila **Celular**, **Probar**.
2. En **Número**, tu celular. En **Plantilla**, `PJSIP/0{numero}@antel`.
3. **Llamar.** Tiene que sonar. Si atendés, la llamada se corta enseguida y el diálogo dice **Atendieron**, con la cadena `PJSIP/099…@antel`.

Lo que no se puede probar antes del corte es una llamada de un puesto: las llamadas de la sala salen con las plantillas guardadas, que dicen `@trunk`. Esa prueba es la primera del corte (D1), y si falla la vuelta atrás son minutos (D3).

## Parte B — El corte

**Cuándo:** fuera del horario de sala, sin llamadas en curso. Reiniciar el PBX corta cualquier llamada activa, y actualizar `ari` lo reinicia.

**Cuánto tarda:** unos 20 minutos con las pruebas. El PBX está abajo menos de uno.

**Orden:** B, C y D1 van en la misma ventana, uno detrás de otro. No se deja el PBX con el tronco nuevo y las plantillas viejas, ni al revés.

### B1. Sin llamadas en curso

**Dónde:** la VM `pbx`. Si no tenés una sesión abierta, entrá como en A2.

```bash
sudo docker exec invoke-pbx asterisk -rx "core show channels concise" | grep -c '^PJSIP/trunk-' || true
```

**Comprobá:** imprime `0`. Si no, esperá: reiniciar ahora corta esas llamadas sin registrar el cierre.

### B2. Guardar lo que hay

**Dónde:** la VM `pbx`.

```bash
sudo cp /etc/invoke/pbx.conf ~/pbx.conf.twilio
grep '^TRUNK_' ~/pbx.conf.twilio
```

**Comprobá:** se ven `TRUNK_HOST`, `TRUNK_IP`, `TRUNK_DOMINIO` y `TRUNK_USUARIO` con los valores de Twilio. Ese archivo es la vuelta atrás.

### B3. Cambiar el tronco

**Dónde:** la VM `pbx`.

```bash
sudo sed -i \
  -e 's|^TRUNK_HOST=.*|TRUNK_HOST=200.125.27.241|' \
  -e 's|^TRUNK_IP=.*|TRUNK_IP=200.125.27.241|' \
  -e 's|^TRUNK_DOMINIO=.*|TRUNK_DOMINIO=200.125.27.241|' \
  /etc/invoke/pbx.conf
grep '^TRUNK_' /etc/invoke/pbx.conf
```

**Comprobá:** los tres dicen `200.125.27.241` y `TRUNK_USUARIO` sigue igual. No lo borres ni toques `TRUNK_CLAVE`: el PBX no arranca sin ellos.

### B4. Reiniciar el PBX

**Dónde:** la VM `pbx`.

```bash
sudo systemctl restart invoke-pbx
sleep 40
sudo systemctl is-active invoke-pbx
sudo docker exec invoke-pbx asterisk -rx "pjsip show aor trunk"
sudo docker exec invoke-pbx asterisk -rx "pjsip show endpoint trunk" | grep -iE "from_domain|match"
```

**Comprobá:**

- `is-active` dice `active`.
- El contacto del `aor trunk` es `sip:200.125.27.241` y figura **Avail**.
- `from_domain` y `Match` dicen `200.125.27.241`.

El tronco de prueba `antel` ya no está: el reinicio lo borró, como estaba previsto.

Si el servicio no levanta: `sudo journalctl -u invoke-pbx -n 50`. Lo más común es una línea de `pbx.conf` mal escrita.

### B5. El identificador de llamante y el archivo de valores

**Dónde:** la Mac, en otra terminal.

1. Anotá el identificador actual, para la vuelta atrás:

```bash
source ~/invoke-despliegue.env
gcloud run services describe ari --region=$REGION \
  --format='yaml(spec.template.spec.containers[0].env)' | grep -A1 INVOKE_CALLER_ID
```

2. Cambialo. Esto crea una revisión nueva de `ari` y la reinicia:

```bash
gcloud run services update ari --region=$REGION --update-env-vars=INVOKE_CALLER_ID=20999316
```

3. Guardá una copia del archivo de valores y dejá ahí los valores nuevos. `gcloud run deploy ari` y la guía de instalación arman las variables desde ese archivo: si queda el valor viejo, un despliegue futuro devuelve `ari` a Twilio sin que nadie lo note.

```bash
cp ~/invoke-despliegue.env ~/invoke-despliegue.env.twilio
sed -i '' \
  -e "s|^export INVOKE_CALLER_ID=.*|export INVOKE_CALLER_ID='20999316'|" \
  -e "s|^export TRUNK_HOST=.*|export TRUNK_HOST=200.125.27.241|" \
  -e "s|^export TRUNK_IP=.*|export TRUNK_IP=200.125.27.241|" \
  -e "s|^export TRUNK_DOMINIO=.*|export TRUNK_DOMINIO=200.125.27.241|" \
  ~/invoke-despliegue.env
grep -E '^export (INVOKE_CALLER_ID|TRUNK_)' ~/invoke-despliegue.env
```

**Comprobá:** el comando del paso 1, repetido, muestra `20999316`, y el archivo muestra `INVOKE_CALLER_ID`, `TRUNK_HOST`, `TRUNK_IP` y `TRUNK_DOMINIO` con los valores nuevos.

## Parte C — Las plantillas de discado

**Este es el paso que, si se olvida, deja la sala sin discar** con el tronco perfectamente conectado. Va enseguida de B, en la misma ventana.

### Por qué cambian

INVOKE guarda cada número normalizado: solo dígitos, sin el 598 y **sin ceros de adelante**. Antel lo quiere como se marca. La diferencia es el cero:

| Tipo | Se marca | INVOKE guarda | Con Twilio | Con Antel |
| --- | --- | --- | --- | --- |
| Celular | `099 123 456` | `99123456` | `PJSIP/+598{numero}@trunk` | **`PJSIP/0{numero}@trunk`** |
| Fijo | `2400 1234` | `24001234` | `PJSIP/+598{numero}@trunk` | `PJSIP/{numero}@trunk` |
| Gratuito | `0800 1234` | `8001234` | `PJSIP/{numero}@trunk` | **`PJSIP/0{numero}@trunk`** |
| Tarifado | `0900 1234` | `9001234` | `PJSIP/{numero}@trunk` | **`PJSIP/0{numero}@trunk`** |
| Corto | `1930` | `1930` | `PJSIP/{numero}@trunk` | Sin cambios |
| Internacionales | `00 58 212 1234567` | `582121234567` | `PJSIP/+{numero}@trunk` | **`PJSIP/00{numero}@trunk`** |

El celular, el gratuito y el tarifado son los que no son obvios: se guardan sin el cero, y sin el cero Antel no los encuentra.

### C1. Ver cómo están

**Dónde:** la VM `pbx`, en la sesión de la Parte B. Primero la conexión a la base, que no queda armada de una sesión a otra:

```bash
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT clave, plantilla FROM invoke.tipo_numero WHERE NOT internacional ORDER BY orden" -c \
  "SELECT plantilla, count(*) FROM invoke.tipo_numero WHERE internacional GROUP BY plantilla"
```

**Comprobá:** `fijo` y `celular` con `PJSIP/+598{numero}@trunk`; `gratuito`, `tarifado` y `corto` con `PJSIP/{numero}@trunk`; y una sola línea de internacionales, `PJSIP/+{numero}@trunk`, con unos doscientos. Si algo es distinto, alguien lo cambió desde Telefonía: anotalo, porque es lo que habría que restaurar en D3. Si aparece otro tipo nacional, su plantilla sigue el mismo criterio: el número como se marca.

### C2. Cambiarlas

**Dónde:** la VM `pbx`, misma sesión.

Una sola transacción: o cambian todas o ninguna. La base exige un autor para cualquier cambio de este catálogo, y sin el `set_config` el `UPDATE` falla. El cambio queda en el historial de **Telefonía** con autor `migracion_antel`.

```bash
sudo docker run --rm -i --network host postgres:16 psql "$ADMIN_DSN" -v ON_ERROR_STOP=1 <<'SQL'
BEGIN;
SELECT set_config('invoke.autor', 'migracion_antel', true);
UPDATE invoke.tipo_numero SET plantilla = 'PJSIP/0{numero}@trunk'  WHERE clave IN ('celular', 'gratuito', 'tarifado');
UPDATE invoke.tipo_numero SET plantilla = 'PJSIP/{numero}@trunk'   WHERE clave = 'fijo';
UPDATE invoke.tipo_numero SET plantilla = 'PJSIP/00{numero}@trunk' WHERE internacional;
COMMIT;
SQL
```

Puede tardar unos segundos: por cada tipo, la base vuelve a revisar que su patrón no se solape con los demás.

**Comprobá:** la salida dice `UPDATE 3`, `UPDATE 1`, `UPDATE` con unos doscientos y `COMMIT`, sin ningún `ERROR`. Repetí el último comando de C1 (el `docker run`): `fijo` con `PJSIP/{numero}@trunk`; `celular`, `gratuito` y `tarifado` con `PJSIP/0{numero}@trunk`; `corto` sin cambios; los internacionales con `PJSIP/00{numero}@trunk`.

Afecta solo a las llamadas que empiezan después: la cadena se arma al originar.

### C3. La lista de números que nunca se discan

Hoy tiene solo el 911: es la pregunta **P-C17b**, que sigue abierta. Con Twilio importaba poco. Con Antel los cortos pueden completar, y el tipo corto viene habilitado en todos los estudios para discado manual: un encuestador puede marcar a mano cualquier corto que no esté en esa lista.

**Conviene completarla antes del corte**, con los números de emergencia y de servicio que decida Equipos. Se carga desde **Administración → Telefonía**, en la sección de números que nunca se discan. Para ver cómo quedó, en la VM:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT numero_normalizado, motivo FROM invoke.numero_prohibido ORDER BY 1"
```

### Lo que se destraba con Antel

Con Twilio quedó sin responder si el tronco completa cortos y 0800: es la pregunta **P-C17** del pedido C17. Después de D1 se puede contestar con **Probar**, en **Administración → Telefonía**: en la fila Gratuito con un 0800 conocido, y en la fila Corto con un corto de un servicio que conozcas.

El 911 también se prueba con **Probar**: INVOKE tiene que negarse antes de discar, porque está en la lista.

**Nunca pruebes el 911 ni otro número de emergencia desde la consola de Asterisk** (`channel originate`). La consola no pasa por INVOKE, y la llamada saldría de verdad.

Si los cortos completan, el tipo corto sigue con `pacer = false`: detrás de un corto suele haber un menú, y el detector de contestador lo cortaría como máquina.

### El identificador de llamante: lo que no es técnico

El número que ve el respondente pasa a ser `20999316`, un fijo de Montevideo. Si el de Twilio era un celular (lo muestra el paso 1 de B5), cambia lo que ve la gente antes de atender, y no se atiende igual un celular que un fijo.

Puede subir la contactabilidad o bajarla, según el público. Lo seguro es que **cambia**, y justo encima del piloto: si se compara antes y después de migrar sin tenerlo en cuenta, se le atribuye al sistema nuevo un efecto que es del número en la pantalla del teléfono. Conviene avisarle a investigación y anotar la fecha del cambio.

## Parte D — Comprobar y volver atrás

### D1. En la misma ventana

1. **Una prueba desde INVOKE.** En **Administración → Telefonía**, **Probar** en la fila **Celular** con tu celular, y en la fila **Fijo** con un fijo conocido, sin tocar la plantilla. Las dos tienen que sonar, y al atender el diálogo dice **Atendieron**. Prueba juntas la plantilla guardada, el identificador de llamante y el tronco.
2. **Una llamada manual desde un puesto** a un celular conocido, con audio en los dos sentidos. Colgá y clasificá el intento.
3. **Que la llamada quedó con la cadena nueva.** En la VM, en la sesión de C (si es una sesión nueva, armá primero `DB_IP` y `ADMIN_DSN` con las dos primeras líneas de C1):

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT ocurrido_en, datos ->> 'numero_normalizado', datos ->> 'tipo_numero', datos ->> 'cadena'
   FROM invoke.evento WHERE tipo = 'llamada_originada' ORDER BY id DESC LIMIT 5"
```

**Comprobá:** la llamada del puesto figura con una cadena `PJSIP/0…@trunk`. Si dice `+598`, C2 no se aplicó.

4. **Que la grabación subió al bucket.** El tronco no debería afectarla, pero es el momento de confirmarlo.

Si alguna de las cuatro falla y no se resuelve en el momento: D3.

### D2. El primer día de operación

| Qué mirar | Qué diría si sale mal |
| --- | --- |
| Tasa de contacto por franja, contra la semana anterior | Si baja, puede ser el identificador de llamante nuevo (Parte C) |
| Proporción de «fuera de servicio» y «no contesta» | Si cambia, Antel puede devolver causas SIP distintas de las de Twilio para la misma situación, y el mapeo de causas a disposiciones necesita revisión |
| Llamadas que fallan al originarse | Formato de número (C2) o el techo de 30 canales |
| Audio en un solo sentido | RTP: que `invoke-pbx-medios` siga en pie |
| Atienden y la llamada no se conecta | Supervisión de atención en la red del operador: a Isbel, con hora y número |

### D3. Volver a Twilio

Mientras no se haya hecho la Parte E, volver son unos minutos. **Las tres cosas van juntas**: con el tronco de Twilio las plantillas de Antel no discan, y Twilio rechaza un `From` que no sea suyo. El firewall no necesita nada: la regla de Twilio sigue en pie hasta E1.

1. **El tronco.** En la VM `pbx` (si es una sesión nueva, entrá como en A2):

```bash
sudo cp ~/pbx.conf.twilio /etc/invoke/pbx.conf
sudo systemctl restart invoke-pbx
sleep 40
sudo docker exec invoke-pbx asterisk -rx "pjsip show aor trunk"
```

**Comprobá:** el contacto vuelve a ser el de Twilio y figura **Avail**.

2. **Las plantillas.** En la misma VM. Si en C1 anotaste alguna plantilla distinta, poné esa en su lugar:

```bash
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
sudo docker run --rm -i --network host postgres:16 psql "$ADMIN_DSN" -v ON_ERROR_STOP=1 <<'SQL'
BEGIN;
SELECT set_config('invoke.autor', 'vuelta_a_twilio', true);
UPDATE invoke.tipo_numero SET plantilla = 'PJSIP/+598{numero}@trunk' WHERE clave IN ('fijo', 'celular');
UPDATE invoke.tipo_numero SET plantilla = 'PJSIP/{numero}@trunk'     WHERE clave IN ('gratuito', 'tarifado');
UPDATE invoke.tipo_numero SET plantilla = 'PJSIP/+{numero}@trunk'    WHERE internacional;
COMMIT;
SQL
```

**Comprobá:** `UPDATE 2`, `UPDATE 2`, `UPDATE` con unos doscientos y `COMMIT`.

3. **El identificador y el archivo de valores.** En la Mac. Cambiá `VALOR_DE_B5` por lo que mostró el paso 1 de B5; si estaba vacío, dejá `INVOKE_CALLER_ID=` sin nada después del igual:

```bash
cp ~/invoke-despliegue.env.twilio ~/invoke-despliegue.env
source ~/invoke-despliegue.env
gcloud run services update ari --region=$REGION --update-env-vars=INVOKE_CALLER_ID=VALOR_DE_B5
```

## Parte E — Después del corte

### E1. Sacar la regla de Twilio, un día después

Recién después de un día entero de operación con Antel. Mientras la regla esté, volver atrás es D3.

**Dónde:** la Mac.

```bash
source ~/invoke-despliegue.env
gcloud compute firewall-rules list --filter='name~invoke-pbx' \
  --format='table(name,sourceRanges.list(),allowed[].map().firewall_rule().list())'
```

**Comprobá:** está `invoke-pbx-sip-antel`, con UDP 5060 desde `200.125.27.241`. Recién entonces:

```bash
gcloud compute firewall-rules delete invoke-pbx-sip --quiet
```

**No borres `invoke-pbx-medios`:** es la de los puestos.

Después de E1, volver a Twilio exige recrear la regla, con la `TRUNK_IP` que quedó en `~/invoke-despliegue.env.twilio`: `gcloud compute firewall-rules create invoke-pbx-sip --network=invoke-vpc --target-tags=pbx --source-ranges=<esa IP> --allow=udp:5060`.

### E2. Cerrar Twilio, una semana después

Cuando el tronco de Antel lleve una semana estable. Mientras el tronco de Twilio siga habilitado, sus credenciales sirven para originar llamadas facturadas a Equipos desde cualquier lugar, y nadie revisa una factura que debería venir en cero.

En la consola de Twilio:

1. Deshabilitá o borrá el **Elastic SIP Trunk**.
2. Borrá la **credential list** asociada, que es lo que autentica.
3. Dejá una **alerta de facturación** en la cuenta: si vuelve a aparecer consumo, algo quedó abierto.

**No deshabilites ni borres el secreto `TRUNK_CLAVE`.** El PBX lo lee en cada arranque y no levanta si no puede. Una vez borrada la credential list, esa clave ya no autentica nada y puede quedar donde está.

La cuenta no se borra: el histórico de llamadas y las facturas sirven para comparar costos. Después de E2, D3 ya no es posible.

### E3. Mirar

Todo lo de la sección de seguridad previene; nada avisa. La forma normal de enterarse de un fraude telefónico es la factura, cuando el daño ya está hecho.

**Una vez por semana, las llamadas al exterior y las de madrugada.** En la Mac:

```bash
source ~/invoke-despliegue.env
gcloud compute ssh pbx --zone=$ZONA --tunnel-through-iap
```

Y en la VM:

```bash
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c "
SELECT (e.ocurrido_en AT TIME ZONE 'America/Montevideo')::date AS dia,
       count(*) AS llamadas,
       count(*) FILTER (WHERE t.internacional) AS al_exterior,
       count(*) FILTER (WHERE extract(hour FROM e.ocurrido_en AT TIME ZONE 'America/Montevideo') NOT BETWEEN 8 AND 21) AS de_22_a_8
FROM invoke.evento e LEFT JOIN invoke.tipo_numero t ON t.clave = e.datos ->> 'tipo_numero'
WHERE e.tipo = 'llamada_originada' AND e.ocurrido_en > now() - interval '7 days'
GROUP BY 1 ORDER BY 1"
```

**Comprobá:** `al_exterior` y `de_22_a_8` en cero, salvo que haya un estudio con muestra en el exterior o con franjas nocturnas. Cualquier otra cosa se mira ese mismo día.

**Pedile a Antel un tope.** Preguntá qué tope de gasto o de minutos internacionales ofrece sobre el tronco. Es lo único que sigue funcionando cuando nadie mira, y conviene pedirlo ahora que se está contratando.

## Para el repositorio

Hay una copia de esta guía en `docs/INVOKE 2 — Pasar del tronco de Twilio al de Antel sobre el SBC de Isbel.md` (commit `9e5906f`), de antes de esta revisión. Tiene errores que acá están corregidos —la red se llama `invoke-vpc` y no `invoke`, la regla de Twilio es `invoke-pbx-sip` y no `invoke-sip`, y la vuelta atrás tocaba versiones de un secreto que no existen—, así que hay que reemplazarla por esta.

No hace falta ningún pedido para Claude Code: `pjsip.conf` no cambia.
